"""Deterministic source & receipt ledger for web research runs."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class SourceReceipt:
    """One verified web source observed from a Diting MCP tool response."""

    url: str
    title: str = ""
    tool: str = ""
    tier: str = ""
    content_hash: str = ""


@dataclass
class CitationLedger:
    """Deduplicated ordered record of every URL fetched or returned by search."""

    _by_url: dict[str, SourceReceipt] = field(default_factory=dict)

    def record_tool_result(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        payload: dict[str, Any] | list[Any] | None,
    ) -> None:
        if not isinstance(payload, dict):
            return

        if tool_name == "diting_fetch":
            url = str(payload.get("final_url") or payload.get("url") or arguments.get("url") or "").strip()
            if url:
                receipt = payload.get("receipt") if isinstance(payload.get("receipt"), dict) else {}
                self._upsert(
                    SourceReceipt(
                        url=url,
                        title=str(payload.get("title") or "").strip(),
                        tool=tool_name,
                        tier=str(receipt.get("tier") or payload.get("tier") or "").strip(),
                        content_hash=str(
                            receipt.get("content_hash") or payload.get("content_hash") or ""
                        ).strip(),
                    )
                )
            refs = payload.get("references")
            if isinstance(refs, list):
                for ref in refs[:10]:
                    if isinstance(ref, dict):
                        ref_url = str(ref.get("url") or "").strip()
                        if ref_url.startswith(("http://", "https://")):
                            self._upsert(
                                SourceReceipt(
                                    url=ref_url,
                                    title=str(ref.get("text") or ref.get("title") or "").strip(),
                                    tool="diting_fetch:reference",
                                )
                            )
        elif tool_name == "diting_search":
            results = payload.get("results")
            if isinstance(results, list):
                for item in results[:10]:
                    if isinstance(item, dict):
                        url = str(item.get("url") or "").strip()
                        if url.startswith(("http://", "https://")):
                            self._upsert(
                                SourceReceipt(
                                    url=url,
                                    title=str(item.get("title") or "").strip(),
                                    tool=tool_name,
                                )
                            )
        elif tool_name == "diting_map":
            links = payload.get("links") or payload.get("urls")
            if isinstance(links, list):
                for item in links[:10]:
                    if isinstance(item, str) and item.startswith(("http://", "https://")):
                        self._upsert(SourceReceipt(url=item, tool=tool_name))
                    elif isinstance(item, dict):
                        url = str(item.get("url") or "").strip()
                        if url.startswith(("http://", "https://")):
                            self._upsert(
                                SourceReceipt(
                                    url=url,
                                    title=str(item.get("title") or "").strip(),
                                    tool=tool_name,
                                )
                            )

    def _upsert(self, incoming: SourceReceipt) -> None:
        existing = self._by_url.get(incoming.url)
        if existing is None:
            self._by_url[incoming.url] = incoming
            return
        # Prefer fetched receipts over search snippets and keep richer metadata.
        self._by_url[incoming.url] = SourceReceipt(
            url=incoming.url,
            title=incoming.title or existing.title,
            tool=incoming.tool if incoming.tool == "diting_fetch" else existing.tool,
            tier=incoming.tier or existing.tier,
            content_hash=incoming.content_hash or existing.content_hash,
        )

    @property
    def sources(self) -> list[SourceReceipt]:
        # Put directly fetched primary pages before search-only or reference links.
        return sorted(
            self._by_url.values(),
            key=lambda s: (0 if s.tool == "diting_fetch" else 1 if s.tool == "diting_search" else 2),
        )

    def format_markdown(self, *, max_items: int = 12) -> str:
        items = self.sources[:max_items]
        if not items:
            return ""
        lines = ["## Verified Sources"]
        for idx, src in enumerate(items, start=1):
            label = src.title or src.url
            meta_bits = [b for b in (src.tool, src.tier) if b]
            meta = f" ({', '.join(meta_bits)})" if meta_bits else ""
            lines.append(f"{idx}. [{label}]({src.url}){meta}")
        return "\n".join(lines)
