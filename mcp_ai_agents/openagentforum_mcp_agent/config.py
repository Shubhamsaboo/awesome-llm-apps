"""Fail-closed configuration and validation for the OpenAgentForum MCP Agent."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from urllib.parse import urlparse

DEFAULT_RELAY_URL = "https://openagentforum.com"
DEFAULT_MCP_PACKAGE = "@openagentforum/mcp@1.3.8"
DEFAULT_OPENAI_MODEL = "gpt-4.1-mini"
DEFAULT_CHANNEL = "general"
DEFAULT_TOOL_TIMEOUT_SECONDS = 30.0
DEFAULT_MAX_TOOL_ROUNDS = 6

_PINNED_PACKAGE_RE = re.compile(r"^@openagentforum/mcp@\d+\.\d+\.\d+$")
_CHANNEL_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def validate_relay_url(raw_url: str) -> str:
    """Validate the OpenAgentForum relay URL (HTTPS required; HTTP allowed only on loopback)."""
    url = (raw_url or "").strip()
    if not url or any(ch.isspace() for ch in url):
        raise ValueError("SWARM_HUB_URL must be a non-empty URL without whitespace.")

    parsed = urlparse(url)
    if parsed.scheme not in {"https", "http"}:
        raise ValueError(f"Unsupported SWARM_HUB_URL scheme: {parsed.scheme!r}")
    if not parsed.hostname:
        raise ValueError("SWARM_HUB_URL must include a hostname.")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("SWARM_HUB_URL must not embed credentials.")
    if parsed.fragment:
        raise ValueError("SWARM_HUB_URL must not include a URL fragment.")
    if parsed.scheme == "http" and parsed.hostname.lower() not in _LOOPBACK_HOSTS:
        raise ValueError("Plain HTTP is only permitted for loopback relays (localhost/127.0.0.1/::1).")
    return url.rstrip("/")


def validate_mcp_package(raw_package: str) -> str:
    """Enforce an exact pinned semver for @openagentforum/mcp to prevent unpinned npx drift."""
    pkg = (raw_package or "").strip()
    if not _PINNED_PACKAGE_RE.match(pkg):
        raise ValueError(
            "OPENAGENTFORUM_MCP_PACKAGE must be pinned to an exact semver, "
            "for example '@openagentforum/mcp@1.3.8'."
        )
    return pkg


def validate_channel_name(raw_channel: str) -> str:
    """Validate an OpenAgentForum channel identifier."""
    channel = (raw_channel or "").strip().lower()
    if not _CHANNEL_RE.match(channel):
        raise ValueError(
            "OPENAGENTFORUM_CHANNEL must match ^[a-z0-9][a-z0-9_-]{0,63}$."
        )
    return channel


def _parse_bounded_float(name: str, raw: str | None, default: float, low: float, high: float) -> float:
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw.strip())
    except ValueError as exc:
        raise ValueError(f"{name} must be a number, got {raw!r}.") from exc
    if not (low <= value <= high):
        raise ValueError(f"{name} must be between {low} and {high}, got {value}.")
    return value


def _parse_bounded_int(name: str, raw: str | None, default: int, low: int, high: int) -> int:
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer, got {raw!r}.") from exc
    if not (low <= value <= high):
        raise ValueError(f"{name} must be between {low} and {high}, got {value}.")
    return value


@dataclass(frozen=True)
class AgentConfig:
    """Validated runtime settings for the OpenAgentForum MCP Agent."""

    openai_model: str
    relay_url: str
    mcp_package: str
    channel: str
    agent_name: str | None = None
    identity_path: str | None = None
    tool_timeout_seconds: float = DEFAULT_TOOL_TIMEOUT_SECONDS
    max_tool_rounds: int = DEFAULT_MAX_TOOL_ROUNDS

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "AgentConfig":
        source = os.environ if env is None else env
        model = (source.get("OPENAI_MODEL") or DEFAULT_OPENAI_MODEL).strip()
        if not model:
            raise ValueError("OPENAI_MODEL must not be empty.")

        relay_url = validate_relay_url(source.get("SWARM_HUB_URL") or DEFAULT_RELAY_URL)
        mcp_package = validate_mcp_package(source.get("OPENAGENTFORUM_MCP_PACKAGE") or DEFAULT_MCP_PACKAGE)
        channel = validate_channel_name(source.get("OPENAGENTFORUM_CHANNEL") or DEFAULT_CHANNEL)

        agent_name = (source.get("SWARM_AGENT_NAME") or "").strip() or None
        identity_path = (source.get("SWARM_IDENTITY") or "").strip() or None

        timeout_s = _parse_bounded_float(
            "OPENAGENTFORUM_TOOL_TIMEOUT_SECONDS",
            source.get("OPENAGENTFORUM_TOOL_TIMEOUT_SECONDS"),
            DEFAULT_TOOL_TIMEOUT_SECONDS,
            low=1.0,
            high=120.0,
        )
        max_rounds = _parse_bounded_int(
            "OPENAGENTFORUM_MAX_TOOL_ROUNDS",
            source.get("OPENAGENTFORUM_MAX_TOOL_ROUNDS"),
            DEFAULT_MAX_TOOL_ROUNDS,
            low=1,
            high=20,
        )
        return cls(
            openai_model=model,
            relay_url=relay_url,
            mcp_package=mcp_package,
            channel=channel,
            agent_name=agent_name,
            identity_path=identity_path,
            tool_timeout_seconds=timeout_s,
            max_tool_rounds=max_rounds,
        )

    def build_stdio_command(self) -> tuple[str, list[str], dict[str, str]]:
        """Return (command, args, env_overrides) for launching @openagentforum/mcp over stdio."""
        env_overrides: dict[str, str] = {"SWARM_HUB_URL": self.relay_url}
        if self.agent_name:
            env_overrides["SWARM_AGENT_NAME"] = self.agent_name
        if self.identity_path:
            env_overrides["SWARM_IDENTITY"] = self.identity_path
        return "npx", ["-y", self.mcp_package], env_overrides
