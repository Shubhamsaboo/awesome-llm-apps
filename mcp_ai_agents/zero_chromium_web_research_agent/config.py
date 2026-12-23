"""Validated runtime configuration for the Zero-Chromium Web Research MCP Agent."""

from __future__ import annotations

import os
from dataclasses import dataclass

DEFAULT_READ_ONLY_TOOLS: tuple[str, ...] = (
    "diting_health",
    "diting_search",
    "diting_fetch",
    "diting_map",
)

DEFAULT_MODEL = "gpt-4.1-mini"
DEFAULT_DITING_BIN = "diting"
DEFAULT_MAX_TOOL_CALLS = 6
DEFAULT_TOOL_TIMEOUT_SECONDS = 30.0
DEFAULT_MAX_TOOL_OUTPUT_CHARS = 10_000


def _parse_int(raw: str | None, default: int, *, minimum: int, maximum: int, name: str) -> int:
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer, got {raw!r}") from exc
    if value < minimum or value > maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}, got {value}")
    return value


def _parse_float(
    raw: str | None, default: float, *, minimum: float, maximum: float, name: str
) -> float:
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw.strip())
    except ValueError as exc:
        raise ValueError(f"{name} must be a number, got {raw!r}") from exc
    if value < minimum or value > maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}, got {value}")
    return value


def parse_tool_allowlist(raw: str | None) -> tuple[str, ...]:
    """Parse a comma-separated tool allowlist or return the safe read-only default."""
    if raw is None or not raw.strip():
        return DEFAULT_READ_ONLY_TOOLS
    seen: list[str] = []
    for part in raw.split(","):
        name = part.strip()
        if name and name not in seen:
            seen.append(name)
    if not seen:
        raise ValueError("allow_tools must contain at least one tool name")
    return tuple(seen)


@dataclass(frozen=True)
class AgentConfig:
    """Bounded configuration loaded from environment variables and CLI overrides."""

    diting_bin: str = DEFAULT_DITING_BIN
    model: str = DEFAULT_MODEL
    api_key: str | None = None
    base_url: str | None = None
    max_tool_calls: int = DEFAULT_MAX_TOOL_CALLS
    tool_timeout_seconds: float = DEFAULT_TOOL_TIMEOUT_SECONDS
    max_tool_output_chars: int = DEFAULT_MAX_TOOL_OUTPUT_CHARS
    allowed_tools: tuple[str, ...] = DEFAULT_READ_ONLY_TOOLS

    @classmethod
    def from_env(
        cls,
        env: dict[str, str] | None = None,
        *,
        diting_bin: str | None = None,
        model: str | None = None,
        max_tool_calls: int | None = None,
        tool_timeout_seconds: float | None = None,
        max_tool_output_chars: int | None = None,
        allow_tools: str | None = None,
    ) -> "AgentConfig":
        source = os.environ if env is None else env
        resolved_bin = (diting_bin or source.get("DITING_BIN") or DEFAULT_DITING_BIN).strip()
        if not resolved_bin:
            raise ValueError("DITING_BIN must not be empty")

        resolved_model = (model or source.get("OPENAI_MODEL") or DEFAULT_MODEL).strip()
        if not resolved_model:
            raise ValueError("OPENAI_MODEL must not be empty")

        resolved_calls = (
            max_tool_calls
            if max_tool_calls is not None
            else _parse_int(
                source.get("MAX_TOOL_CALLS"),
                DEFAULT_MAX_TOOL_CALLS,
                minimum=1,
                maximum=25,
                name="MAX_TOOL_CALLS",
            )
        )
        if not 1 <= resolved_calls <= 25:
            raise ValueError(f"max_tool_calls must be between 1 and 25, got {resolved_calls}")

        resolved_timeout = (
            tool_timeout_seconds
            if tool_timeout_seconds is not None
            else _parse_float(
                source.get("TOOL_TIMEOUT_SECONDS"),
                DEFAULT_TOOL_TIMEOUT_SECONDS,
                minimum=1.0,
                maximum=180.0,
                name="TOOL_TIMEOUT_SECONDS",
            )
        )
        if not 1.0 <= resolved_timeout <= 180.0:
            raise ValueError(
                f"tool_timeout_seconds must be between 1.0 and 180.0, got {resolved_timeout}"
            )

        resolved_output = (
            max_tool_output_chars
            if max_tool_output_chars is not None
            else _parse_int(
                source.get("MAX_TOOL_OUTPUT_CHARS"),
                DEFAULT_MAX_TOOL_OUTPUT_CHARS,
                minimum=500,
                maximum=50_000,
                name="MAX_TOOL_OUTPUT_CHARS",
            )
        )
        if not 500 <= resolved_output <= 50_000:
            raise ValueError(
                f"max_tool_output_chars must be between 500 and 50000, got {resolved_output}"
            )

        base_url = (source.get("OPENAI_BASE_URL") or "").strip() or None
        api_key = (source.get("OPENAI_API_KEY") or "").strip() or None

        return cls(
            diting_bin=resolved_bin,
            model=resolved_model,
            api_key=api_key,
            base_url=base_url,
            max_tool_calls=resolved_calls,
            tool_timeout_seconds=resolved_timeout,
            max_tool_output_chars=resolved_output,
            allowed_tools=parse_tool_allowlist(allow_tools),
        )
