"""Environment-driven configuration for the SaveSlot MCP Agent."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Mapping

DEFAULT_MODEL = "gpt-4o-mini"
DEFAULT_SAVESLOT_COMMAND = "saveslot"
DEFAULT_MAX_TOOL_ROUNDS = 8
DEFAULT_TOOL_TIMEOUT_SECONDS = 30.0
DEFAULT_MAX_RESULT_CHARS = 16_000


def _parse_positive_int(raw: str | None, default: int, name: str) -> int:
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"{name} must be a positive integer, got {raw!r}.") from exc
    if value <= 0:
        raise ValueError(f"{name} must be greater than 0, got {value}.")
    return value


def _parse_positive_float(raw: str | None, default: float, name: str) -> float:
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw.strip())
    except ValueError as exc:
        raise ValueError(f"{name} must be a positive number, got {raw!r}.") from exc
    if value <= 0:
        raise ValueError(f"{name} must be greater than 0, got {value}.")
    return value


@dataclass(frozen=True)
class AgentConfig:
    """Validated runtime settings for connecting to an LLM and SaveSlot MCP."""

    openai_api_key: str
    openai_model: str = DEFAULT_MODEL
    openai_base_url: str | None = None
    saveslot_command: str = DEFAULT_SAVESLOT_COMMAND
    saveslot_token: str | None = None
    read_only: bool = False
    max_tool_rounds: int = DEFAULT_MAX_TOOL_ROUNDS
    tool_timeout_seconds: float = DEFAULT_TOOL_TIMEOUT_SECONDS
    max_result_chars: int = DEFAULT_MAX_RESULT_CHARS

    @classmethod
    def from_env(
        cls,
        env: Mapping[str, str] | None = None,
        *,
        read_only: bool = False,
        require_api_key: bool = True,
    ) -> "AgentConfig":
        source = os.environ if env is None else env
        api_key = (source.get("OPENAI_API_KEY") or "").strip()
        if require_api_key and not api_key:
            raise ValueError(
                "OPENAI_API_KEY is required. Set it in your environment or .env file."
            )

        model = (source.get("OPENAI_MODEL") or DEFAULT_MODEL).strip() or DEFAULT_MODEL
        base_url = (source.get("OPENAI_BASE_URL") or "").strip() or None
        command = (
            source.get("SAVESLOT_COMMAND") or DEFAULT_SAVESLOT_COMMAND
        ).strip() or DEFAULT_SAVESLOT_COMMAND
        token = (source.get("SAVESLOT_TOKEN") or "").strip() or None

        max_rounds = _parse_positive_int(
            source.get("SAVESLOT_MAX_TOOL_ROUNDS"),
            DEFAULT_MAX_TOOL_ROUNDS,
            "SAVESLOT_MAX_TOOL_ROUNDS",
        )
        timeout_seconds = _parse_positive_float(
            source.get("SAVESLOT_TOOL_TIMEOUT_SECONDS"),
            DEFAULT_TOOL_TIMEOUT_SECONDS,
            "SAVESLOT_TOOL_TIMEOUT_SECONDS",
        )

        return cls(
            openai_api_key=api_key,
            openai_model=model,
            openai_base_url=base_url,
            saveslot_command=command,
            saveslot_token=token,
            read_only=read_only,
            max_tool_rounds=max_rounds,
            tool_timeout_seconds=timeout_seconds,
        )

    def build_mcp_env(
        self, base_env: Mapping[str, str] | None = None
    ) -> dict[str, str]:
        """Build the child process environment for `saveslot mcp`."""
        env = dict(os.environ if base_env is None else base_env)
        if self.saveslot_token:
            env["SAVESLOT_TOKEN"] = self.saveslot_token
        else:
            # Never forward an empty SAVESLOT_TOKEN because the CLI rejects empty values.
            if "SAVESLOT_TOKEN" in env and not env["SAVESLOT_TOKEN"].strip():
                del env["SAVESLOT_TOKEN"]
        return env
