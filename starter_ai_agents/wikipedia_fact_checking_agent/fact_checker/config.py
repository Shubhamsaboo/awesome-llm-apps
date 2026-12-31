"""Configuration and API key handling for the Wikipedia Fact-Checking Agent."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

DEFAULT_BASE_URL = "https://wikivectors.com"
DEFAULT_OPENAI_MODEL = "gpt-4.1-mini"


def clean_api_key(value: str | None) -> str:
    """Normalize an API key by trimming whitespace, matching quotes, and optional Bearer prefix."""
    if not value:
        return ""
    cleaned = value.strip()
    for _ in range(2):
        if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in ("'", '"'):
            cleaned = cleaned[1:-1].strip()
        if cleaned.lower().startswith("bearer "):
            cleaned = cleaned[7:].strip()
    return cleaned


def resolve_wikivectors_key(
    api_key: str | None = None,
    env: Mapping[str, str] | None = None,
) -> str:
    """Resolve WikiVectors API key: explicit arg > WIKIVECTORS_KEY > WIKIVECTORS_API_KEY."""
    source_env = os.environ if env is None else env
    candidates = (
        api_key,
        source_env.get("WIKIVECTORS_KEY"),
        source_env.get("WIKIVECTORS_API_KEY"),
    )
    for raw in candidates:
        cleaned = clean_api_key(raw)
        if cleaned:
            return cleaned
    raise ValueError(
        "Missing WikiVectors API key. Set WIKIVECTORS_KEY (or WIKIVECTORS_API_KEY). "
        "Get a free key at https://wikivectors.com/account"
    )


def validate_base_url(url: str) -> str:
    """Validate that a base URL uses https://, has a host, and carries no credentials."""
    cleaned = (url or "").strip()
    parts = urlsplit(cleaned)
    if parts.scheme.lower() != "https":
        raise ValueError("WIKIVECTORS_BASE_URL must use https://")
    if not parts.hostname:
        raise ValueError("WIKIVECTORS_BASE_URL must include a valid host")
    if parts.username is not None or parts.password is not None:
        raise ValueError("WIKIVECTORS_BASE_URL must not contain embedded credentials")
    return cleaned.rstrip("/")


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


@dataclass(frozen=True)
class Settings:
    """Validated runtime settings for the fact-checker."""

    wikivectors_key: str
    wikivectors_base_url: str = DEFAULT_BASE_URL
    openai_api_key: str | None = None
    openai_model: str = DEFAULT_OPENAI_MODEL
    max_claims: int = 10
    max_steps: int = 6
    timeout_s: int = 30


def load_settings(
    *,
    api_key: str | None = None,
    env: Mapping[str, str] | None = None,
    max_claims: int = 10,
    max_steps: int = 6,
    timeout_s: int = 30,
) -> Settings:
    """Build validated Settings from explicit overrides and environment variables."""
    source_env = os.environ if env is None else env
    wv_key = resolve_wikivectors_key(api_key=api_key, env=source_env)
    base_url = validate_base_url(source_env.get("WIKIVECTORS_BASE_URL") or DEFAULT_BASE_URL)
    openai_key = clean_api_key(source_env.get("OPENAI_API_KEY")) or None
    openai_model = (source_env.get("OPENAI_MODEL") or DEFAULT_OPENAI_MODEL).strip() or DEFAULT_OPENAI_MODEL
    return Settings(
        wikivectors_key=wv_key,
        wikivectors_base_url=base_url,
        openai_api_key=openai_key,
        openai_model=openai_model,
        max_claims=_clamp(int(max_claims), 1, 10),
        max_steps=_clamp(int(max_steps), 1, 12),
        timeout_s=max(5, int(timeout_s)),
    )
