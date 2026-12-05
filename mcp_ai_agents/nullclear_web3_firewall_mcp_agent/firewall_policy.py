"""Deterministic input validation and fail-closed firewall policy enforcement."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

SUPPORTED_CHAINS = frozenset(
    {"base", "eth", "arbitrum", "optimism", "polygon", "bsc", "solana"}
)

EVM_ADDRESS_RE = re.compile(r"^0x[a-fA-F0-9]{40}$")
HEX_DATA_RE = re.compile(r"^0x(?:[a-fA-F0-9]{2})*$")
SOLANA_ADDRESS_RE = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")
OPENAI_TOOL_NAME_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")

SAFE_ACTIONS = frozenset({"EXECUTE_SAFE"})
WARN_ACTIONS = frozenset({"CAUTION_HIGH_RISK"})
BLOCK_ACTIONS = frozenset(
    {"ABORT_CRITICAL_TRAP", "ABORT_DRAINER_APPROVAL", "ABORT_WILL_REVERT"}
)

MAX_TOOL_OUTPUT_CHARS = 8_000


@dataclass(frozen=True)
class PolicyDecision:
    """Deterministic decision returned after evaluating a firewall report."""

    verdict: str  # "ALLOW" | "WARN" | "BLOCK"
    action: str
    reason: str
    fail_closed: bool = False


def validate_chain(chain: str) -> str:
    """Validate and normalize a target blockchain identifier."""
    normalized = chain.strip().lower()
    if normalized not in SUPPORTED_CHAINS:
        supported = ", ".join(sorted(SUPPORTED_CHAINS))
        raise ValueError(f"Unsupported chain {chain!r}. Expected one of: {supported}")
    return normalized


def validate_address(chain: str, address: str) -> str:
    """Validate an EVM 0x address or Solana base58 public key."""
    normalized_chain = validate_chain(chain)
    cleaned = address.strip()
    if normalized_chain == "solana":
        if not SOLANA_ADDRESS_RE.match(cleaned):
            raise ValueError(f"Invalid Solana address: {address!r}")
        return cleaned
    if not EVM_ADDRESS_RE.match(cleaned):
        raise ValueError(f"Invalid EVM address for chain {normalized_chain!r}: {address!r}")
    return cleaned


def validate_calldata(data: str) -> str:
    """Validate 0x-prefixed even-length hex calldata."""
    cleaned = data.strip()
    if not HEX_DATA_RE.match(cleaned):
        raise ValueError("Calldata must be 0x-prefixed even-length hexadecimal bytes.")
    return cleaned


def evaluate_firewall_report(
    report: dict[str, Any] | None,
    *,
    allow_caution: bool = False,
) -> PolicyDecision:
    """Enforce a fail-closed policy on NullClear's recommendedAgentAction."""
    if not isinstance(report, dict):
        return PolicyDecision(
            verdict="BLOCK",
            action="ABORT_MALFORMED_REPORT",
            reason="Firewall response was missing or not a JSON object (fail-closed).",
            fail_closed=True,
        )

    action = str(report.get("recommendedAgentAction") or "").strip()
    if action in SAFE_ACTIONS:
        return PolicyDecision(
            verdict="ALLOW",
            action=action,
            reason="Pre-sign checks passed with no detected honeypot, drainer, or revert trap.",
        )
    if action in WARN_ACTIONS:
        verdict = "WARN" if allow_caution else "BLOCK"
        reason = (
            "Elevated risk flagged (CAUTION_HIGH_RISK); proceeding only because --allow-caution is set."
            if allow_caution
            else "Elevated risk flagged (CAUTION_HIGH_RISK); blocked by default fail-closed policy."
        )
        return PolicyDecision(verdict=verdict, action=action, reason=reason)
    if action in BLOCK_ACTIONS:
        return PolicyDecision(
            verdict="BLOCK",
            action=action,
            reason=f"Critical on-chain risk detected ({action}); signing aborted.",
        )

    return PolicyDecision(
        verdict="BLOCK",
        action=action or "ABORT_UNKNOWN_VERDICT",
        reason=f"Unrecognized or missing recommendedAgentAction ({action!r}); blocked fail-closed.",
        fail_closed=True,
    )


def convert_mcp_tools_to_openai(mcp_tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert MCP tool definitions to OpenAI function-calling tool specs."""
    converted: list[dict[str, Any]] = []
    for tool in mcp_tools:
        name = str(tool.get("name") or "")
        if not OPENAI_TOOL_NAME_RE.match(name):
            raise ValueError(f"MCP tool {name!r} is not a valid OpenAI function name.")
        schema = tool.get("inputSchema") or {"type": "object", "properties": {}}
        if not isinstance(schema, dict) or schema.get("type") != "object":
            raise ValueError(f"MCP tool {name!r} must define an object inputSchema.")
        converted.append(
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": str(tool.get("description") or "").strip(),
                    "parameters": schema,
                },
            }
        )
    return converted


def format_bounded_tool_output(payload: Any, max_chars: int = MAX_TOOL_OUTPUT_CHARS) -> str:
    """Serialize tool output deterministically and truncate oversized payloads."""
    if isinstance(payload, str):
        text = payload
    else:
        text = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False)
    if len(text) <= max_chars:
        return text
    suffix = f"\n... [truncated {len(text) - max_chars} chars]"
    return text[: max(0, max_chars - len(suffix))] + suffix
