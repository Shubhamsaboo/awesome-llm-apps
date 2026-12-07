"""Starter coding and security review agent powered by Inference.net.

Supports both Inference.net's OpenAI-compatible Chat Completions endpoint
(https://api.inference.net/v1/chat/completions) and native Anthropic Messages
endpoint (https://api.inference.net/v1/messages) with stable prefix prompts
for automatic prompt caching and Zero Data Retention (ZDR) by default.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import sys
from typing import Any, Callable
import urllib.error
import urllib.request

DEFAULT_MODEL = "moonshotai/kimi-k3.1-pro"
DEFAULT_OPENAI_BASE_URL = "https://api.inference.net/v1"
DEFAULT_ANTHROPIC_BASE_URL = "https://api.inference.net"
DEFAULT_TIMEOUT_SECONDS = 60.0
MAX_FILE_BYTES = 128_000

# Keep this prefix byte-identical across turns so automatic prefix caching hits.
SYSTEM_PROMPT = (
    "You are a concise senior security and software engineer reviewing source code. "
    "Identify concrete bugs, security vulnerabilities, and performance defects. "
    "Return actionable findings with file path, severity (high, medium, low), "
    "line reference if available, and a minimal fix."
)


@dataclass(frozen=True)
class AgentConfig:
    api_key: str
    model: str = DEFAULT_MODEL
    base_url: str = DEFAULT_OPENAI_BASE_URL
    api_mode: str = "openai"
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "AgentConfig":
        source = os.environ if env is None else env
        api_key = source.get("INFERENCE_API_KEY", "").strip()
        if not api_key:
            raise ValueError("INFERENCE_API_KEY is required")

        api_mode = source.get("INFERENCE_API_MODE", "openai").strip().lower()
        if api_mode not in {"openai", "anthropic"}:
            raise ValueError("INFERENCE_API_MODE must be 'openai' or 'anthropic'")

        default_base = (
            DEFAULT_ANTHROPIC_BASE_URL
            if api_mode == "anthropic"
            else DEFAULT_OPENAI_BASE_URL
        )
        base_url = source.get("INFERENCE_BASE_URL", default_base).strip().rstrip("/")
        model = source.get("INFERENCE_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
        return cls(
            api_key=api_key,
            model=model,
            base_url=base_url,
            api_mode=api_mode,
        )


@dataclass(frozen=True)
class ReviewResult:
    content: str
    model: str
    input_tokens: int
    cached_input_tokens: int
    output_tokens: int


HttpTransport = Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]]


def build_endpoint_and_payload(
    config: AgentConfig,
    user_prompt: str,
    max_tokens: int = 2048,
) -> tuple[str, dict[str, str], dict[str, Any]]:
    """Build URL, headers, and JSON body for OpenAI or Anthropic mode."""
    headers = {
        "Authorization": f"Bearer {config.api_key}",
        "Content-Type": "application/json",
    }
    if config.api_mode == "anthropic":
        base = config.base_url[:-3] if config.base_url.endswith("/v1") else config.base_url
        url = f"{base}/v1/messages"
        headers["anthropic-version"] = "2023-06-01"
        payload: dict[str, Any] = {
            "model": config.model,
            "max_tokens": max_tokens,
            "system": SYSTEM_PROMPT,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        return url, headers, payload

    url = f"{config.base_url}/chat/completions"
    payload = {
        "model": config.model,
        "max_tokens": max_tokens,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
    }
    return url, headers, payload


def parse_response(api_mode: str, raw: dict[str, Any], fallback_model: str) -> ReviewResult:
    """Parse completion text and token usage (including cached prefix reads)."""
    model = str(raw.get("model") or fallback_model)
    usage = raw.get("usage") or {}

    if api_mode == "anthropic":
        blocks = raw.get("content") or []
        text_parts = [
            str(block.get("text", ""))
            for block in blocks
            if isinstance(block, dict) and block.get("type") == "text"
        ]
        content = "\n".join(part for part in text_parts if part).strip()
        input_tokens = int(usage.get("input_tokens") or 0)
        cached_tokens = int(usage.get("cache_read_input_tokens") or 0)
        output_tokens = int(usage.get("output_tokens") or 0)
        return ReviewResult(
            content=content,
            model=model,
            input_tokens=input_tokens,
            cached_input_tokens=cached_tokens,
            output_tokens=output_tokens,
        )

    choices = raw.get("choices") or []
    message = choices[0].get("message", {}) if choices else {}
    content = str(message.get("content") or "").strip()
    prompt_details = usage.get("prompt_tokens_details") or {}
    input_tokens = int(usage.get("prompt_tokens") or 0)
    cached_tokens = int(prompt_details.get("cached_tokens") or 0)
    output_tokens = int(usage.get("completion_tokens") or 0)
    return ReviewResult(
        content=content,
        model=model,
        input_tokens=input_tokens,
        cached_input_tokens=cached_tokens,
        output_tokens=output_tokens,
    )


def default_http_post(
    url: str,
    headers: dict[str, str],
    payload: dict[str, Any],
    timeout_seconds: float,
) -> dict[str, Any]:
    """Execute a bounded JSON POST request using Python stdlib."""
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url=url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Inference.net HTTP {exc.code}: {detail}") from exc


def load_code_context(paths: list[Path], max_file_bytes: int = MAX_FILE_BYTES) -> str:
    """Read target source files with an explicit per-file byte bound."""
    sections: list[str] = []
    for path in paths:
        data = path.read_bytes()
        if len(data) > max_file_bytes:
            raise ValueError(
                f"{path} exceeds max size ({len(data)} > {max_file_bytes} bytes)"
            )
        text = data.decode("utf-8", errors="replace")
        sections.append(f"### File: {path}\n```\n{text}\n```")
    return "\n\n".join(sections)


def review_code(
    config: AgentConfig,
    code_context: str,
    task: str,
    transport: HttpTransport = default_http_post,
) -> ReviewResult:
    """Send a bounded review prompt to Inference.net and parse the response."""
    user_prompt = f"Task: {task}\n\n{code_context}"
    url, headers, payload = build_endpoint_and_payload(config, user_prompt)
    raw = transport(url, headers, payload, config.timeout_seconds)
    return parse_response(config.api_mode, raw, fallback_model=config.model)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Review source files with Inference.net open-weight models."
    )
    parser.add_argument("files", nargs="+", type=Path, help="Source files to review")
    parser.add_argument(
        "--task",
        default="Audit for bugs, security issues, and missing edge cases.",
        help="Review objective",
    )
    args = parser.parse_args(argv)

    config = AgentConfig.from_env()
    context = load_code_context(args.files)
    result = review_code(config, context, args.task)

    print(result.content)
    print(
        f"\n[model={result.model} input={result.input_tokens} "
        f"cached={result.cached_input_tokens} output={result.output_tokens}]",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
