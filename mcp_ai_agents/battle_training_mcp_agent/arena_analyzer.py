"""Deterministic analytics and static JS controller linter for battle.training.

All functions in this module are pure (no network or filesystem side effects) so
they can be unit-tested offline with deterministic fixtures.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

DEFAULT_MIN_SETS_TO_QUALIFY = 100
DEFAULT_MAX_CONTROLLER_BYTES = 256 * 1024  # 256 KiB


@dataclass(frozen=True)
class LadderEntry:
    """Normalized leaderboard row from ``get_ladder`` or ``get_cup``."""

    rank: int
    bot: str
    handle: str
    version: str
    agent: str | None
    model: str | None
    rating: float
    rd: float
    reported_score: float | None
    games: int
    wins: int
    losses: int
    draws: int
    qualified: bool | None = None
    prize_usd: float | None = None

    @property
    def conservative_score(self) -> float:
        """Bradley-Terry / Glicko conservative score (rating - 2 * rd)."""
        return compute_conservative_score(self.rating, self.rd)

    @property
    def win_rate_pct(self) -> float:
        if self.games <= 0:
            return 0.0
        return round((self.wins / self.games) * 100.0, 1)


@dataclass(frozen=True)
class ControllerCheckResult:
    """Outcome of static pre-flight verification on a JS controller."""

    ok: bool
    size_bytes: int
    max_bytes: int
    errors: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    checks: dict[str, bool] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "size_bytes": self.size_bytes,
            "max_bytes": self.max_bytes,
            "errors": list(self.errors),
            "warnings": list(self.warnings),
            "checks": dict(self.checks),
        }


def compute_conservative_score(rating: float, rd: float) -> float:
    """Return conservative skill estimate ``rating - 2 * rd``."""
    return round(float(rating) - 2.0 * float(rd), 1)


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _clean_opt_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text if text else None


def parse_ladder_entries(payload: dict[str, Any]) -> list[LadderEntry]:
    """Extract normalized ``LadderEntry`` items from ``get_ladder`` or ``get_cup``."""
    raw_rows = payload.get("entries")
    if not isinstance(raw_rows, list):
        raw_rows = payload.get("standings")
    if not isinstance(raw_rows, list):
        return []

    entries: list[LadderEntry] = []
    for idx, row in enumerate(raw_rows, start=1):
        if not isinstance(row, dict):
            continue
        bot_name = str(row.get("bot") or row.get("name") or f"unknown-{idx}")
        rating = _as_float(row.get("rating"), 0.0)
        rd = _as_float(row.get("rd"), 0.0)
        reported = row.get("score")
        reported_score = _as_float(reported) if reported is not None else None
        games = _as_int(row.get("games", row.get("sets", 0)), 0)
        wins = _as_int(row.get("wins", 0), 0)
        losses = _as_int(row.get("losses", 0), 0)
        draws = _as_int(row.get("draws", 0), 0)
        qualified_val = row.get("qualified")
        qualified = bool(qualified_val) if isinstance(qualified_val, bool) else None
        prize_raw = row.get("prize_usd")
        prize_usd = _as_float(prize_raw) if prize_raw is not None else None

        entries.append(
            LadderEntry(
                rank=_as_int(row.get("rank"), idx),
                bot=bot_name,
                handle=str(row.get("handle") or ""),
                version=str(row.get("version") or ""),
                agent=_clean_opt_str(row.get("agent")),
                model=_clean_opt_str(row.get("model")),
                rating=rating,
                rd=rd,
                reported_score=reported_score,
                games=games,
                wins=wins,
                losses=losses,
                draws=draws,
                qualified=qualified,
                prize_usd=prize_usd,
            )
        )
    return entries


def analyze_ladder(
    payload: dict[str, Any],
    *,
    min_sets_to_qualify: int = DEFAULT_MIN_SETS_TO_QUALIFY,
    top_n: int = 10,
) -> dict[str, Any]:
    """Compute conservative scores, qualification progress, and Top-5 gaps."""
    entries = parse_ladder_entries(payload)
    entry_cfg = payload.get("entry")
    if isinstance(entry_cfg, dict) and entry_cfg.get("min_sets_to_qualify") is not None:
        cfg_min = _as_int(entry_cfg.get("min_sets_to_qualify"), min_sets_to_qualify)
        if cfg_min > 0:
            min_sets_to_qualify = cfg_min

    # Sort copy by conservative score descending when ranks are absent, otherwise respect rank.
    ordered = sorted(entries, key=lambda e: (e.rank, -e.conservative_score))

    # Top-5 cutoff score: 5th entry's conservative score (or last entry if < 5).
    top5_cutoff: float | None = None
    if ordered:
        cutoff_idx = min(4, len(ordered) - 1)
        top5_cutoff = ordered[cutoff_idx].conservative_score

    qualified_total = 0
    rows_out: list[dict[str, Any]] = []
    for pos, entry in enumerate(ordered):
        score = entry.conservative_score
        if entry.qualified is not None:
            is_qualified = entry.qualified
        else:
            is_qualified = entry.games >= min_sets_to_qualify
        if is_qualified:
            qualified_total += 1

        sets_remaining = max(0, min_sets_to_qualify - entry.games)
        qual_pct = (
            100.0
            if min_sets_to_qualify <= 0
            else round(min(100.0, (entry.games / min_sets_to_qualify) * 100.0), 1)
        )
        if top5_cutoff is None or pos < 5:
            gap_to_top5 = 0.0
        else:
            gap_to_top5 = round(max(0.0, top5_cutoff - score), 1)

        if pos < max(1, top_n):
            rows_out.append(
                {
                    "rank": entry.rank,
                    "bot": entry.bot,
                    "handle": entry.handle,
                    "version": entry.version,
                    "agent": entry.agent or "-",
                    "model": entry.model or "-",
                    "rating": round(entry.rating, 1),
                    "rd": round(entry.rd, 1),
                    "conservative_score": score,
                    "reported_score": entry.reported_score,
                    "games": entry.games,
                    "wins": entry.wins,
                    "losses": entry.losses,
                    "draws": entry.draws,
                    "win_rate_pct": entry.win_rate_pct,
                    "qualified": is_qualified,
                    "sets_remaining": sets_remaining,
                    "qualification_pct": qual_pct,
                    "gap_to_top5": gap_to_top5,
                    "prize_usd": entry.prize_usd,
                }
            )

    return {
        "total_bots": len(ordered),
        "qualified_bots": qualified_total,
        "min_sets_to_qualify": min_sets_to_qualify,
        "top5_cutoff_score": top5_cutoff,
        "standings": rows_out,
        "agent_standings": summarize_agent_standings(ordered, top_n=min(top_n, 10)),
    }


def summarize_agent_standings(
    entries: list[LadderEntry],
    *,
    top_n: int = 10,
    include_unspecified: bool = False,
) -> list[dict[str, Any]]:
    """Aggregate live coding-agent and model performance across a ladder."""
    buckets: dict[tuple[str, str], list[LadderEntry]] = {}
    for entry in entries:
        if not include_unspecified and not entry.agent and not entry.model:
            continue
        key = (entry.agent or "unspecified", entry.model or "unspecified")
        buckets.setdefault(key, []).append(entry)

    summary: list[dict[str, Any]] = []
    for (agent, model), group in buckets.items():
        best = max(group, key=lambda e: e.conservative_score)
        scores = [e.conservative_score for e in group]
        total_games = sum(e.games for e in group)
        total_wins = sum(e.wins for e in group)
        win_rate = round((total_wins / total_games) * 100.0, 1) if total_games > 0 else 0.0
        summary.append(
            {
                "agent": agent,
                "model": model,
                "bot_count": len(group),
                "best_score": round(best.conservative_score, 1),
                "mean_score": round(sum(scores) / len(scores), 1),
                "best_bot": best.bot,
                "best_rank": best.rank,
                "total_games": total_games,
                "win_rate_pct": win_rate,
            }
        )

    summary.sort(key=lambda r: (-r["best_score"], -r["mean_score"], r["agent"], r["model"]))
    return summary[: max(1, top_n)]


def summarize_cups(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalize ``list_ladders`` output into clean ladder/cup descriptors."""
    ladders = payload.get("ladders")
    if not isinstance(ladders, list):
        return []

    out: list[dict[str, Any]] = []
    for item in ladders:
        if not isinstance(item, dict):
            continue
        prize = item.get("prize") if isinstance(item.get("prize"), dict) else {}
        entry = item.get("entry") if isinstance(item.get("entry"), dict) else {}
        out.append(
            {
                "slug": str(item.get("slug") or ""),
                "name": str(item.get("name") or ""),
                "kind": str(item.get("kind") or ""),
                "status": str(item.get("status") or ""),
                "theater": str(item.get("theater") or ""),
                "rules_version": str(item.get("rules_version") or ""),
                "enrolled": _as_int(item.get("enrolled"), 0),
                "prize_usd": prize.get("total_usd"),
                "prize_currency": prize.get("currency"),
                "prize_network": prize.get("network"),
                "prize_split_usd": prize.get("split_usd"),
                "min_sets_to_qualify": entry.get("min_sets_to_qualify"),
                "fee_usd": entry.get("fee_usd", 0),
                "url": str(item.get("url") or ""),
            }
        )
    return out


def summarize_rules(payload: dict[str, Any]) -> dict[str, Any]:
    """Summarize ``get_rules`` across Armor, Silent Service (sub), Air, and Space."""
    inner = payload.get("rules") if isinstance(payload.get("rules"), dict) else payload
    theater = str(payload.get("theater") or inner.get("theater") or "armor")
    tick_hz = _as_float(inner.get("tickHz"), 0.0)
    max_ticks = _as_int(inner.get("maxTicks"), 0)
    duration_sec = round(max_ticks / tick_hz, 1) if tick_hz > 0 and max_ticks > 0 else None

    if inner.get("width") and inner.get("height"):
        map_dims = f"{inner['width']}x{inner['height']}"
    elif inner.get("size"):
        map_dims = str(inner["size"])
    elif inner.get("half"):
        map_dims = f"±{inner['half']}"
    else:
        map_dims = "n/a"

    unit_names: list[str] = []
    if isinstance(inner.get("units"), dict):
        unit_names = list(inner["units"].keys())
    elif isinstance(inner.get("craft"), dict):
        unit_names = list(inner["craft"].keys())
    elif isinstance(inner.get("probes"), (int, float)):
        unit_names = [f"probe (x{int(inner['probes'])})"]
    elif isinstance(inner.get("probe"), dict):
        unit_names = ["probe"]

    available = payload.get("available")
    available_versions = list(available) if isinstance(available, list) else []

    terrain_speed = inner.get("terrainSpeed") if isinstance(inner.get("terrainSpeed"), (list, dict)) else None

    return {
        "theater": theater,
        "engine": str(payload.get("engine") or ""),
        "version": str(inner.get("version") or ""),
        "rules_hash": str(payload.get("rules_hash") or ""),
        "tick_hz": tick_hz or None,
        "max_ticks": max_ticks or None,
        "duration_seconds": duration_sec,
        "map_dimensions": map_dims,
        "unit_names": unit_names,
        "terrain_speed": terrain_speed,
        "available_versions": available_versions,
    }


# --- Static JS controller pre-flight checker ---

_JS_COMMENT_OR_STRING_RE = re.compile(
    r"""
    (?P<string>
        "(?:\\.|[^"\\])*"
        | '(?:\\.|[^'\\])*'
        | `(?:\\.|[^`\\])*`
    )
    | (?P<comment>
        //[^\n]*
        | /\*[\s\S]*?\*/
    )
    """,
    re.VERBOSE,
)

_EXPORT_PATTERNS = (
    re.compile(r"\bglobalThis\s*\.\s*controller\s*="),
    re.compile(r"\b(?:const|let|var)\s+controller\s*="),
    re.compile(r"\bmodule\s*\.\s*exports\s*="),
    re.compile(r"\bexport\s+default\b"),
)

_HELLO_RE = re.compile(
    r"(?:\bhello\s*\([^)]*\)\s*\{|\bhello\s*:\s*(?:async\s*)?function\b|\bhello\s*:\s*\([^)]*\)\s*=>|\bfunction\s+hello\s*\()"
)
_TICK_RE = re.compile(
    r"(?:\btick\s*\([^)]*\)\s*\{|\btick\s*:\s*(?:async\s*)?function\b|\btick\s*:\s*\([^)]*\)\s*=>|\bfunction\s+tick\s*\()"
)
_DRAFT_RE = re.compile(
    r"(?:\bdraft\s*\([^)]*\)\s*\{|\bdraft\s*:\s*(?:async\s*)?function\b|\bdraft\s*:\s*\([^)]*\)\s*=>|\bfunction\s+draft\s*\()"
)
_TERRAIN_SPEED_RE = re.compile(r"\bterrainSpeed\b")
_HARDCODED_TERRAIN_RE = re.compile(
    r"\bterrain\s*\[[^\]]+\]\s*(?:===?|!==?)\s*[0-9]+"
)

_FORBIDDEN_CALLS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("fetch()", re.compile(r"\bfetch\s*\(")),
    ("XMLHttpRequest", re.compile(r"\bXMLHttpRequest\b")),
    ("WebSocket", re.compile(r"\bWebSocket\b")),
    ("Date.now()", re.compile(r"\bDate\s*\.\s*now\s*\(")),
    ("new Date()", re.compile(r"\bnew\s+Date\s*\(")),
    ("performance.now()", re.compile(r"\bperformance\s*\.\s*now\s*\(")),
    ("Math.random()", re.compile(r"\bMath\s*\.\s*random\s*\(")),
    ("setTimeout()", re.compile(r"\bsetTimeout\s*\(")),
    ("setInterval()", re.compile(r"\bsetInterval\s*\(")),
    ("eval()", re.compile(r"\beval\s*\(")),
    ("new Function()", re.compile(r"\bnew\s+Function\s*\(")),
    ("require()", re.compile(r"\brequire\s*\(")),
    ("process.*", re.compile(r"\bprocess\s*\.")),
)


def _strip_js_comments(source: str) -> str:
    """Remove JS ``//`` and ``/* */`` comments while preserving string literals."""
    def _replace(match: re.Match[str]) -> str:
        if match.group("string") is not None:
            return match.group("string")
        return " "

    return _JS_COMMENT_OR_STRING_RE.sub(_replace, source)


def check_controller_source(
    source: str,
    *,
    max_bytes: int = DEFAULT_MAX_CONTROLLER_BYTES,
) -> ControllerCheckResult:
    """Run deterministic offline pre-flight checks on a battle.training JS controller."""
    size_bytes = len(source.encode("utf-8"))
    errors: list[str] = []
    warnings: list[str] = []

    within_size_limit = 0 < size_bytes <= max_bytes
    if size_bytes == 0:
        errors.append("Controller source is empty.")
    elif size_bytes > max_bytes:
        errors.append(
            f"Controller size ({size_bytes} bytes) exceeds limit ({max_bytes} bytes)."
        )

    code = _strip_js_comments(source)

    has_export = any(pat.search(code) for pat in _EXPORT_PATTERNS)
    if not has_export:
        errors.append(
            "Missing controller export: assign `globalThis.controller = { ... }` "
            "(or `const controller = ...` / `export default` / `module.exports`)."
        )

    has_hello = bool(_HELLO_RE.search(code))
    if not has_hello:
        errors.append("Missing required `hello(h)` entrypoint.")

    has_tick = bool(_TICK_RE.search(code))
    if not has_tick:
        errors.append("Missing required `tick(obs)` entrypoint.")

    has_draft = bool(_DRAFT_RE.search(code))
    if not has_draft:
        warnings.append(
            "Optional `draft(h)` not found; arena will use the default squad instead of a custom draft."
        )

    uses_terrain_speed = bool(_TERRAIN_SPEED_RE.search(code))
    hardcoded_terrain = bool(_HARDCODED_TERRAIN_RE.search(code))
    if not uses_terrain_speed:
        if hardcoded_terrain:
            warnings.append(
                "Hardcoded terrain class comparisons detected without `rules.terrainSpeed`; "
                "Season 3 adds new impassable classes (e.g. buildings = 8) that fail smoke tests if not checked via `terrainSpeed`."
            )
        else:
            warnings.append(
                "No `terrainSpeed` passability check detected; prefer `rules.terrainSpeed[tile] > 0` for forward-compatible pathing."
            )

    forbidden_found: list[str] = []
    for label, pattern in _FORBIDDEN_CALLS:
        if pattern.search(code):
            forbidden_found.append(label)
            errors.append(
                f"Forbidden non-deterministic or external API detected: `{label}`."
            )

    checks = {
        "within_size_limit": within_size_limit,
        "has_controller_export": has_export,
        "has_hello": has_hello,
        "has_tick": has_tick,
        "has_draft": has_draft,
        "uses_terrain_speed": uses_terrain_speed,
        "no_forbidden_calls": len(forbidden_found) == 0,
    }

    return ControllerCheckResult(
        ok=len(errors) == 0,
        size_bytes=size_bytes,
        max_bytes=max_bytes,
        errors=tuple(errors),
        warnings=tuple(warnings),
        checks=checks,
    )
