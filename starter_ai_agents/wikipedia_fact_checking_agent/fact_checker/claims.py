"""Deterministic claim extraction, verdict models, and report formatting."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal

CC_BY_SA_ATTRIBUTION = (
    "Text from English Wikipedia under CC BY-SA 4.0, cited by exact revision permalink."
)

Verdict = Literal["supported", "contradicted", "unverified"]

_BULLET_RE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True)
class SourceRef:
    """One Wikipedia source paragraph pinned to its exact revision."""

    title: str
    permalink: str
    revision_id: int | None = None
    snippet: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "permalink": self.permalink,
            "revision_id": self.revision_id,
            "snippet": self.snippet,
        }


@dataclass(frozen=True)
class ClaimVerdict:
    """Fact-check verdict for a single claim with supporting citations."""

    claim: str
    verdict: Verdict
    explanation: str
    sources: list[SourceRef] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "claim": self.claim,
            "verdict": self.verdict,
            "explanation": self.explanation,
            "sources": [s.to_dict() for s in self.sources],
        }


@dataclass(frozen=True)
class FactCheckReport:
    """Full fact-check report containing verdicts and CC BY-SA 4.0 attribution."""

    mode: Literal["direct", "agent"]
    claims: list[ClaimVerdict]
    attribution: str = CC_BY_SA_ATTRIBUTION

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "claims": [c.to_dict() for c in self.claims],
            "attribution": self.attribution,
        }


def extract_claims(text: str, max_claims: int = 10) -> list[str]:
    """Split bulleted, numbered, or prose text into deduplicated claims."""
    if not text or max_claims <= 0:
        return []

    raw_candidates: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if _BULLET_RE.match(stripped):
            item = _BULLET_RE.sub("", stripped).strip()
            if item:
                raw_candidates.append(item)
        else:
            for part in _SENTENCE_SPLIT_RE.split(stripped):
                part = part.strip()
                if part:
                    raw_candidates.append(part)

    deduped: list[str] = []
    seen: set[str] = set()
    for candidate in raw_candidates:
        cleaned = " ".join(candidate.split())
        if not cleaned or cleaned in ("-", "*", "•"):
            continue
        key = cleaned.casefold()
        if key in seen:
            continue
        seen.add(key)
        deduped.append(cleaned)
        if len(deduped) >= max_claims:
            break
    return deduped


def format_markdown(report: FactCheckReport) -> str:
    """Render a FactCheckReport as readable Markdown with revision permalinks."""
    lines = [f"# Wikipedia Fact-Check Report ({report.mode} mode)", ""]
    for idx, item in enumerate(report.claims, start=1):
        label = item.verdict.upper()
        lines.append(f"## {idx}. [{label}] {item.claim}")
        if item.explanation:
            lines.append(item.explanation)
        if item.sources:
            lines.append("Sources:")
            for src in item.sources:
                rev_suffix = f" (rev {src.revision_id})" if src.revision_id else ""
                if src.permalink:
                    lines.append(f"- [{src.title}]({src.permalink}){rev_suffix}")
                else:
                    lines.append(f"- {src.title}{rev_suffix}")
        lines.append("")
    lines.append(f"_{report.attribution}_")
    return "\n".join(lines)
