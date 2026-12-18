"""Environment configuration and validation for the Social Growth MCP Agent.

SPDX-License-Identifier: Apache-2.0
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Mapping
from urllib.parse import urlparse

DEFAULT_OPENAI_MODEL = "gpt-5.4-mini"
DEFAULT_DOCS_MCP_URL = "https://docs.zumpo.io/api/mcp"
DEFAULT_WORKSPACE_MCP_URL = "https://api.zumpo.io/mcp"
DEFAULT_MAX_TOOL_CALLS = 8
DEFAULT_HTTP_TIMEOUT_SECONDS = 30.0
MAX_ALLOWED_TOOL_CALLS = 25

_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


class ConfigurationError(ValueError):
    """Raised when environment configuration is invalid or unsafe."""


def validate_endpoint_url(url: str, *, label: str) -> str:
    """Validate an MCP or OAuth URL (HTTPS or loopback HTTP only, no credentials)."""
    cleaned = url.strip()
    if not cleaned:
        raise ConfigurationError(f"{label} must not be empty.")
    parsed = urlparse(cleaned)
    if parsed.fragment:
        raise ConfigurationError(f"{label} must not contain a URL fragment: {cleaned!r}")
    if parsed.username or parsed.password:
        raise ConfigurationError(f"{label} must not contain embedded credentials.")
    host = (parsed.hostname or "").lower()
    if not host:
        raise ConfigurationError(f"{label} must include a hostname: {cleaned!r}")
    if parsed.scheme == "https":
        return cleaned.rstrip("/")
    if parsed.scheme == "http" and host in _LOOPBACK_HOSTS:
        return cleaned.rstrip("/")
    raise ConfigurationError(
        f"{label} must use https:// (or loopback http:// for local testing): {cleaned!r}"
    )


def validate_mcp_access_token(token: str | None) -> str | None:
    """Validate optional OAuth 2.1 access token for the hosted MCP endpoint.

    Zumpo's hosted MCP server (`POST https://api.zumpo.io/mcp`) only accepts OAuth 2.1
    access tokens (`zmcp_at_...`) and explicitly rejects static REST API keys (`sk_...`).
    """
    if token is None:
        return None
    cleaned = token.strip()
    if not cleaned:
        return None
    if cleaned.startswith("sk_"):
        raise ConfigurationError(
            "Static REST API keys (sk_...) are rejected by POST https://api.zumpo.io/mcp. "
            "Use an OAuth 2.1 access token (zmcp_at_...) obtained via PKCE S256 + Dynamic "
            "Client Registration, or leave ZUMPO_MCP_ACCESS_TOKEN empty for Docs-only mode."
        )
    if any(ch.isspace() for ch in cleaned):
        raise ConfigurationError("ZUMPO_MCP_ACCESS_TOKEN must not contain whitespace.")
    return cleaned


def _parse_int(value: str | None, *, default: int, minimum: int, maximum: int, name: str) -> int:
    if value is None or not value.strip():
        return default
    try:
        parsed = int(value.strip())
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be an integer, got {value!r}.") from exc
    if parsed < minimum or parsed > maximum:
        raise ConfigurationError(
            f"{name} must be between {minimum} and {maximum}, got {parsed}."
        )
    return parsed


def _parse_float(
    value: str | None, *, default: float, minimum: float, maximum: float, name: str
) -> float:
    if value is None or not value.strip():
        return default
    try:
        parsed = float(value.strip())
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be a number, got {value!r}.") from exc
    if parsed < minimum or parsed > maximum:
        raise ConfigurationError(
            f"{name} must be between {minimum} and {maximum}, got {parsed}."
        )
    return parsed


@dataclass(frozen=True)
class AgentConfig:
    """Validated runtime configuration for the Social & Paid Ads Growth MCP Agent."""

    openai_api_key: str | None
    openai_model: str = DEFAULT_OPENAI_MODEL
    openai_base_url: str | None = None
    docs_mcp_url: str = DEFAULT_DOCS_MCP_URL
    workspace_mcp_url: str = DEFAULT_WORKSPACE_MCP_URL
    workspace_access_token: str | None = None
    max_tool_calls: int = DEFAULT_MAX_TOOL_CALLS
    http_timeout_seconds: float = DEFAULT_HTTP_TIMEOUT_SECONDS

    @property
    def workspace_enabled(self) -> bool:
        return bool(self.workspace_access_token)

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "AgentConfig":
        source = os.environ if env is None else env
        raw_api_key = (source.get("OPENAI_API_KEY") or "").strip() or None
        model = (source.get("OPENAI_MODEL") or DEFAULT_OPENAI_MODEL).strip()
        if not model:
            raise ConfigurationError("OPENAI_MODEL must not be empty.")

        raw_base_url = (source.get("OPENAI_BASE_URL") or "").strip()
        base_url = (
            validate_endpoint_url(raw_base_url, label="OPENAI_BASE_URL")
            if raw_base_url
            else None
        )
        docs_url = validate_endpoint_url(
            source.get("ZUMPO_DOCS_MCP_URL") or DEFAULT_DOCS_MCP_URL,
            label="ZUMPO_DOCS_MCP_URL",
        )
        workspace_url = validate_endpoint_url(
            source.get("ZUMPO_MCP_URL") or DEFAULT_WORKSPACE_MCP_URL,
            label="ZUMPO_MCP_URL",
        )
        access_token = validate_mcp_access_token(source.get("ZUMPO_MCP_ACCESS_TOKEN"))
        max_tool_calls = _parse_int(
            source.get("MAX_TOOL_CALLS"),
            default=DEFAULT_MAX_TOOL_CALLS,
            minimum=1,
            maximum=MAX_ALLOWED_TOOL_CALLS,
            name="MAX_TOOL_CALLS",
        )
        timeout = _parse_float(
            source.get("MCP_HTTP_TIMEOUT_SECONDS"),
            default=DEFAULT_HTTP_TIMEOUT_SECONDS,
            minimum=1.0,
            maximum=120.0,
            name="MCP_HTTP_TIMEOUT_SECONDS",
        )
        return cls(
            openai_api_key=raw_api_key,
            openai_model=model,
            openai_base_url=base_url,
            docs_mcp_url=docs_url,
            workspace_mcp_url=workspace_url,
            workspace_access_token=access_token,
            max_tool_calls=max_tool_calls,
            http_timeout_seconds=timeout,
        )
