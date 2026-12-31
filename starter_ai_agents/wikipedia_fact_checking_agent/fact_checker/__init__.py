"""Wikipedia Fact-Checking Agent powered by WikiVectors."""

from .claims import (
    CC_BY_SA_ATTRIBUTION,
    ClaimVerdict,
    FactCheckReport,
    SourceRef,
    extract_claims,
    format_markdown,
)
from .config import (
    DEFAULT_BASE_URL,
    DEFAULT_OPENAI_MODEL,
    Settings,
    clean_api_key,
    load_settings,
    resolve_wikivectors_key,
    validate_base_url,
)
from .verifier import AgentFactChecker, DirectFactChecker

__all__ = [
    "CC_BY_SA_ATTRIBUTION",
    "DEFAULT_BASE_URL",
    "DEFAULT_OPENAI_MODEL",
    "AgentFactChecker",
    "ClaimVerdict",
    "DirectFactChecker",
    "FactCheckReport",
    "Settings",
    "SourceRef",
    "clean_api_key",
    "extract_claims",
    "format_markdown",
    "load_settings",
    "resolve_wikivectors_key",
    "validate_base_url",
]
