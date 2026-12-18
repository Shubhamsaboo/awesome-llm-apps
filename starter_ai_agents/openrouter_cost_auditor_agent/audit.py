#!/usr/bin/env python3
"""
OpenRouter vs Jarbird — Live Terminal Overpayment Receipt Auditor (zero-dep Python 3)

Run directly in 3 seconds:
  curl -sL https://raw.githubusercontent.com/elevenyellow/openrouter-vs-jarbird-live/main/audit.py | python3

Examples:
  python3 audit.py --model anthropic/claude-opus-5.5 --in-m 40 --out-m 10
  python3 audit.py --spend 500 --model anthropic/claude-sonnet-5.5
  python3 audit.py --csv openrouter_activity.csv
  python3 audit.py --plain   # Slack / Bluesky copy-paste receipt
  python3 audit.py --json    # Machine-readable audit output
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import urllib.error
import urllib.request
from collections import defaultdict
from typing import Any

SIGHTINGS_URL = "https://jarbird.com/api/v1/sightings"
OR_CREDIT_FEE = 0.055
OUTLIER_MAX_PCT = 95.0
DEFAULT_MODEL = "anthropic/claude-opus-5.5"
DEFAULT_IN_M = 40.0
DEFAULT_OUT_M = 10.0

# Subtle ANSI styling (disabled automatically when not a TTY or --no-color/--plain)
class Style:
    def __init__(self, enabled: bool) -> None:
        self.enabled = enabled

    def _w(self, code: str, text: str) -> str:
        return f"\033[{code}m{text}\033[0m" if self.enabled else text

    def bold(self, t: str) -> str: return self._w("1", t)
    def dim(self, t: str) -> str: return self._w("2", t)
    def lime(self, t: str) -> str: return self._w("1;92", t)
    def red(self, t: str) -> str: return self._w("1;91", t)
    def yellow(self, t: str) -> str: return self._w("1;93", t)
    def cyan(self, t: str) -> str: return self._w("1;96", t)
    def inv_red(self, t: str) -> str: return self._w("1;97;41", t)
    def inv_lime(self, t: str) -> str: return self._w("1;30;102", t)


def to_float(val: Any) -> float | None:
    if val is None or val == "":
        return None
    try:
        x = float(val)
        return x if x >= 0 else None
    except (TypeError, ValueError):
        return None


def fmt_rate(per_m: float) -> str:
    if per_m >= 0.10:
        return f"${per_m:.2f}"
    if per_m >= 0.01:
        return f"${per_m:.3f}"
    return f"${per_m:.4f}"


def fmt_usd(amount: float) -> str:
    return f"${amount:,.2f}"


def fetch_sightings(url: str, timeout: float = 12.0) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "jarbird-openrouter-audit-cli/1.0",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    return payload.get("data", payload)


def parse_catalogue(data: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], dict[str, int]]:
    markup = to_float(data.get("markup_rate")) or 0.0

    # Count relay statuses anonymously (NEVER emit internal relay aliases)
    counts = {"admitted": 0, "quarantined": 0, "banned": 0}
    for entry in data.get("birds") or []:
        st = str(entry.get("status") or "").lower()
        if st in counts:
            counts[st] += 1

    models: dict[str, dict[str, Any]] = {}
    for m in data.get("models") or []:
        mid = str(m.get("id") or "")
        if not mid or ":batch" in mid:
            continue
        lp = m.get("list_pricing") or {}
        or_in_tok = to_float(lp.get("prompt"))
        or_out_tok = to_float(lp.get("completion"))
        if or_in_tok is None or or_out_tok is None or (or_in_tok == 0 and or_out_tok == 0):
            continue

        or_in_m = or_in_tok * 1_000_000.0
        or_out_m = or_out_tok * 1_000_000.0
        or_blend = 4.0 * or_in_m + or_out_m

        best_in_m = or_in_m
        best_out_m = or_out_m
        best_blend = or_blend

        for r in m.get("birds") or []:
            if str(r.get("status") or "").lower() != "admitted":
                continue
            rp = r.get("pricing") or {}
            rin = to_float(rp.get("prompt"))
            rout = to_float(rp.get("completion"))
            if rin is None or rout is None:
                continue
            cand_in = min(or_in_m, rin * 1_000_000.0 * (1.0 + markup))
            cand_out = min(or_out_m, rout * 1_000_000.0 * (1.0 + markup))
            cand_blend = 4.0 * cand_in + cand_out
            if cand_blend < best_blend:
                best_in_m, best_out_m, best_blend = cand_in, cand_out, cand_blend

        save_pct = ((or_blend - best_blend) / or_blend * 100.0) if or_blend > 0 else 0.0
        is_outlier = save_pct > OUTLIER_MAX_PCT
        mult = (or_blend / best_blend) if best_blend > 0 else 1.0

        models[mid] = {
            "id": mid,
            "or_in_m": or_in_m,
            "or_out_m": or_out_m,
            "jb_in_m": best_in_m,
            "jb_out_m": best_out_m,
            "save_pct": save_pct,
            "mult": mult,
            "outlier": is_outlier,
            "cheaper": (save_pct >= 0.5) and (not is_outlier),
        }

    return models, counts


def normalize_model_id(raw: str, catalogue: dict[str, dict[str, Any]]) -> str | None:
    s = raw.strip()
    if not s:
        return None
    if s in catalogue:
        return s
    low = s.lower()
    for mid in catalogue:
        if mid.lower() == low:
            return mid
    for mid in catalogue:
        if mid.lower().endswith("/" + low):
            return mid
    for mid in catalogue:
        if low in mid.lower():
            return mid
    return None


def audit_csv(csv_path: str, catalogue: dict[str, dict[str, Any]]) -> dict[str, Any]:
    by_model: dict[str, dict[str, float]] = defaultdict(lambda: {"in_m": 0.0, "out_m": 0.0, "rows": 0.0})
    unmatched_rows = 0
    total_rows = 0

    with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise ValueError("CSV file has no header row.")
        fields = {c.strip().lower(): c for c in reader.fieldnames}

        def pick(row: dict[str, str], candidates: tuple[str, ...]) -> str:
            for c in candidates:
                if c in fields:
                    v = row.get(fields[c], "")
                    if v is not None and str(v).strip() != "":
                        return str(v).strip()
            return ""

        for row in reader:
            total_rows += 1
            raw_m = pick(row, ("model_permaslug", "model", "model_id", "slug"))
            mid = normalize_model_id(raw_m, catalogue)
            if not mid or catalogue[mid]["outlier"]:
                unmatched_rows += 1
                continue

            in_tok = to_float(pick(row, ("tokens_prompt", "prompt_tokens", "input_tokens", "native_tokens_prompt")))
            out_tok = to_float(pick(row, ("tokens_completion", "completion_tokens", "output_tokens", "native_tokens_completion")))
            if in_tok is not None or out_tok is not None:
                by_model[mid]["in_m"] += (in_tok or 0.0) / 1_000_000.0
                by_model[mid]["out_m"] += (out_tok or 0.0) / 1_000_000.0
                by_model[mid]["rows"] += 1
            else:
                cost = to_float(pick(row, ("cost_total", "usage", "cost", "total_cost")))
                if cost and cost > 0:
                    m = catalogue[mid]
                    blend = 4.0 * m["or_in_m"] + m["or_out_m"]
                    if blend > 0:
                        units = cost / blend
                        by_model[mid]["in_m"] += 4.0 * units
                        by_model[mid]["out_m"] += 1.0 * units
                        by_model[mid]["rows"] += 1

    or_list_total = 0.0
    jb_total = 0.0
    breakdown: list[dict[str, Any]] = []

    for mid, agg in by_model.items():
        m = catalogue[mid]
        or_cost = agg["in_m"] * m["or_in_m"] + agg["out_m"] * m["or_out_m"]
        jb_cost = agg["in_m"] * m["jb_in_m"] + agg["out_m"] * m["jb_out_m"]
        or_list_total += or_cost
        jb_total += jb_cost
        breakdown.append({
            "model": mid,
            "in_m": agg["in_m"],
            "out_m": agg["out_m"],
            "or_cost": or_cost,
            "jb_cost": jb_cost,
            "diff": max(0.0, or_cost - jb_cost),
        })

    breakdown.sort(key=lambda x: x["diff"], reverse=True)
    or_fee = or_list_total * OR_CREDIT_FEE
    or_with_fee = or_list_total + or_fee
    extra = max(0.0, or_with_fee - jb_total)
    mult = (or_list_total / jb_total) if jb_total > 0 else 1.0

    return {
        "mode": "csv",
        "csv_path": csv_path,
        "total_rows": total_rows,
        "matched_models": len(breakdown),
        "unmatched_rows": unmatched_rows,
        "or_list": or_list_total,
        "or_fee": or_fee,
        "or_total": or_with_fee,
        "jb_total": jb_total,
        "extra": extra,
        "mult": mult,
        "breakdown": breakdown[:6],
    }


def pad_line(left: str, right: str, width: int = 58) -> str:
    gap = max(1, width - len(left) - len(right))
    return f"{left}{' ' * gap}{right}"


def render_receipt(
    snapshot: str,
    markup_rate: float,
    counts: dict[str, int],
    catalogue: dict[str, dict[str, Any]],
    calc: dict[str, Any],
    st: Style,
    plain: bool = False,
) -> str:
    W = 60
    teeth = "^" * (W + 4)
    dash = "-" * W
    eq = "=" * W

    def box(text: str = "") -> str:
        vis = text
        return f"| {vis:<{W}} |"

    lines: list[str] = []
    if plain:
        lines.append(f"OPENROUTER OVERPAYMENT RECEIPT ({snapshot})")
        if calc["mode"] == "csv":
            lines.append(f"CSV Audit: {calc['matched_models']} supported models ({calc['total_rows']} rows)")
        else:
            lines.append(
                f"Model: {calc['model']} ({calc['in_m']:.1f}M in / {calc['out_m']:.1f}M out)"
            )
            lines.append(
                f"Rates/1M: OpenRouter {fmt_rate(calc['or_in_m'])}/{fmt_rate(calc['or_out_m'])} vs Jarbird {fmt_rate(calc['jb_in_m'])}/{fmt_rate(calc['jb_out_m'])} (-{calc['save_pct']:.1f}%)"
            )
        lines.append(f"OpenRouter list + 5.5% fee: {fmt_usd(calc['or_total'])} (PAYING {calc['mult']:.1f}x ROUTE COST)")
        lines.append(f"Jarbird lowest admitted route ({markup_rate*100:.0f}% beta markup): {fmt_usd(calc['jb_total'])}")
        lines.append(f"Overpaid: {fmt_usd(calc['extra'])} ({fmt_usd(calc['extra'] * 12)}/yr at this pace)")
        lines.append(f"Relay register: {counts['admitted']} admitted, {counts['quarantined']} quarantined, {counts['banned']} banned")
        lines.append("Note: relays see & may log ordinary prompts; pass {\"provider\":{\"zdr\":true}} for secrets (OpenRouter only).")
        lines.append("Live compare: https://jarbird.com/compare/ | https://elevenyellow.github.io/openrouter-vs-jarbird-live/")
        return "\n".join(lines)

    markup_label = f"{markup_rate*100:.0f}% BETA MARKUP"
    lines.append(st.dim(teeth))
    lines.append(f"| {st.bold('OPENROUTER OVERPAYMENT RECEIPT'.center(W))} |")
    lines.append(f"| {st.dim(('LIVE SNAPSHOT: ' + snapshot + ' · ' + markup_label).center(W))} |")

    stamp_txt = f"  [ PAYING {calc['mult']:.1f}x ROUTE COST ]  "
    pad_l = (W - len(stamp_txt)) // 2
    pad_r = W - len(stamp_txt) - pad_l
    lines.append(f"| {' ' * pad_l}{st.inv_red(stamp_txt)}{' ' * pad_r} |")
    lines.append(box(eq))

    if calc["mode"] == "csv":
        lines.append(box(pad_line("AUDIT MODE", f"CSV ({calc['matched_models']} models matched)", W)))
        lines.append(box(pad_line("ROWS SCANNED", f"{calc['total_rows']} ({calc['unmatched_rows']} skipped)", W)))
        if calc["breakdown"]:
            lines.append(box(dash))
            for item in calc["breakdown"]:
                m_short = item["model"][:33]
                val = f"-{fmt_usd(item['diff'])}"
                lines.append(box(pad_line(m_short, val, W)))
    else:
        lines.append(box(pad_line("MODEL", calc["model"], W)))
        lines.append(box(pad_line("WORKLOAD VOLUME", f"{calc['in_m']:.1f}M in / {calc['out_m']:.1f}M out", W)))
        lines.append(box(pad_line("OPENROUTER LIST (1M)", f"{fmt_rate(calc['or_in_m'])} / {fmt_rate(calc['or_out_m'])}", W)))
        jb_pair = f"{fmt_rate(calc['jb_in_m'])} / {fmt_rate(calc['jb_out_m'])} (-{calc['save_pct']:.1f}%)"
        lines.append(f"| {st.lime(pad_line('JARBIRD ROUTE (1M)', jb_pair, W))} |")

    lines.append(box(dash))
    lines.append(box(pad_line("OPENROUTER LIST SUBTOTAL", fmt_usd(calc["or_list"]), W)))
    lines.append(box(pad_line("OPENROUTER 5.5% CREDIT FEE", "+" + fmt_usd(calc["or_fee"]), W)))
    lines.append(f"| {st.bold(pad_line('TOTAL AT OPENROUTER', fmt_usd(calc['or_total']), W))} |")
    lines.append(box(dash))
    lines.append(f"| {st.lime(pad_line(f'JARBIRD SPOT ({markup_label})', fmt_usd(calc['jb_total']), W))} |")
    lines.append(f"| {st.red(pad_line('EXTRA PAID (OVERPAYMENT)', fmt_usd(calc['extra']), W))} |")
    if calc["mode"] != "csv":
        lines.append(f"| {st.red(pad_line('AT THIS MONTHLY PACE / YEAR', fmt_usd(calc['extra'] * 12.0), W))} |")
    lines.append(box(eq))

    # Top live spreads (outlier-filtered <=95%)
    top = sorted(
        (m for m in catalogue.values() if m["cheaper"]),
        key=lambda x: (-x["save_pct"], x["id"]),
    )
    # Show diverse flagship slice (Opus, GPT, Sonnet, etc.)
    preferred = [
        "anthropic/claude-opus-5.5",
        "openai/gpt-6.2-sol",
        "anthropic/claude-sonnet-5.5",
        "anthropic/claude-haiku-5.5",
    ]
    shown: list[dict[str, Any]] = []
    seen: set[str] = set()
    for pid in preferred:
        if pid in catalogue and catalogue[pid]["cheaper"]:
            shown.append(catalogue[pid])
            seen.add(pid)
    for m in top:
        if len(shown) >= 5:
            break
        if m["id"] not in seen:
            shown.append(m)
            seen.add(m["id"])

    lines.append(f"| {st.bold('LIVE CHEAPEST ADMITTED SPREADS (<=95% FILTERED)'.ljust(W))} |")
    for m in shown:
        left = f"{m['id'][:29]:<29} {fmt_rate(m['jb_in_m'])}/{fmt_rate(m['jb_out_m'])}"
        right = f"-{m['save_pct']:.1f}% ({m['mult']:.1f}x)"
        lines.append(f"| {st.lime(pad_line(left, right, W))} |")

    lines.append(box(dash))
    reg_line = (
        f"RELAY REGISTER: {counts['admitted']} ADMITTED · "
        f"{counts['quarantined']} QUARANTINED · {counts['banned']} BANNED"
    )
    lines.append(f"| {st.yellow(reg_line.ljust(W))} |")
    lines.append(box("Audited via quality & canary probes. Capped at OR list."))
    lines.append(box(dash))
    lines.append(f"| {st.bold('READ BEFORE ROUTING (NO BS):'.ljust(W))} |")
    lines.append(box("* Third-party relays see and may log ordinary prompts."))
    lines.append(box("* Do NOT send secrets/PII to cheap relays. Pass"))
    lines.append(box('  {"provider":{"zdr":true}} -> OpenRouter only (0% beta).'))
    lines.append(box("* Scope: POST /api/v1/chat/completions (anthropic/* &"))
    lines.append(box("  openai/* text models only; no Anthropic /v1/messages)."))
    lines.append(box("* Rails: $1 USDC on Base/Polygon/Arbitrum ($10 Eth USDC/"))
    lines.append(box("  USDT) or pitch our AI judge for $5-$20 starter balance"))
    lines.append(box("  while today's $50/day pool is open (spam = $0)."))
    lines.append(box(eq))
    lines.append(f"| {st.cyan(pad_line('LIVE COMPARE:', 'https://jarbird.com/compare/', W))} |")
    lines.append(f"| {st.cyan(pad_line('START TESTING:', 'https://jarbird.com/app/signup', W))} |")
    lines.append(f"| {st.dim(' ||| || |||| | ||| || ||| |||| | || ||| |||| ||| || |||| '.center(W))} |")
    lines.append(st.dim(teeth))

    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Print a live OpenRouter vs Jarbird overpayment thermal receipt from jarbird.com/api/v1/sightings.",
    )
    ap.add_argument("--model", default=DEFAULT_MODEL, help=f"Model ID (default: {DEFAULT_MODEL})")
    ap.add_argument("--in-m", type=float, default=None, help="Monthly input tokens in millions (default: 40)")
    ap.add_argument("--out-m", type=float, default=None, help="Monthly output tokens in millions (default: 10)")
    ap.add_argument("--spend", type=float, default=None, help="Monthly OpenRouter list spend in USD (uses 4:1 in/out mix)")
    ap.add_argument("--csv", default=None, help="Path to an exported OpenRouter usage CSV file")
    ap.add_argument("--plain", action="store_true", help="Print compact copy-pasteable receipt for Slack/Bluesky")
    ap.add_argument("--json", action="store_true", help="Emit JSON summary")
    ap.add_argument("--no-color", action="store_true", help="Disable ANSI terminal colors")
    ap.add_argument("--url", default=SIGHTINGS_URL, help=argparse.SUPPRESS)
    args = ap.parse_args()

    try:
        data = fetch_sightings(args.url)
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        print(f"error: failed to fetch live sightings from {args.url}: {exc}", file=sys.stderr)
        return 1

    snapshot = str(data.get("prices_as_of") or "unknown")
    markup_rate = to_float(data.get("markup_rate")) or 0.0
    catalogue, counts = parse_catalogue(data)
    if not catalogue:
        print("error: no models parsed from live sightings.", file=sys.stderr)
        return 1

    if args.csv:
        try:
            calc = audit_csv(args.csv, catalogue)
        except Exception as exc:
            print(f"error: failed to audit CSV {args.csv}: {exc}", file=sys.stderr)
            return 1
    else:
        mid = normalize_model_id(args.model, catalogue)
        if not mid:
            print(f"error: model '{args.model}' not found in live sightings.", file=sys.stderr)
            return 1
        m = catalogue[mid]
        if m["outlier"]:
            fallback = normalize_model_id(DEFAULT_MODEL, catalogue) or next(iter(catalogue))
            print(
                f"note: '{mid}' currently shows a >{OUTLIER_MAX_PCT:.0f}% outlier spread; falling back to '{fallback}'.",
                file=sys.stderr,
            )
            mid = fallback
            m = catalogue[mid]

        if args.spend is not None and args.spend > 0:
            blend = 4.0 * m["or_in_m"] + m["or_out_m"]
            units = args.spend / blend if blend > 0 else 0.0
            in_m = 4.0 * units
            out_m = 1.0 * units
        else:
            in_m = args.in_m if args.in_m is not None else DEFAULT_IN_M
            out_m = args.out_m if args.out_m is not None else DEFAULT_OUT_M

        or_list = in_m * m["or_in_m"] + out_m * m["or_out_m"]
        or_fee = or_list * OR_CREDIT_FEE
        or_total = or_list + or_fee
        jb_total = in_m * m["jb_in_m"] + out_m * m["jb_out_m"]
        extra = max(0.0, or_total - jb_total)
        mult = (or_list / jb_total) if jb_total > 0 else 1.0
        calc = {
            "mode": "estimate",
            "model": mid,
            "in_m": in_m,
            "out_m": out_m,
            "or_in_m": m["or_in_m"],
            "or_out_m": m["or_out_m"],
            "jb_in_m": m["jb_in_m"],
            "jb_out_m": m["jb_out_m"],
            "save_pct": m["save_pct"],
            "or_list": or_list,
            "or_fee": or_fee,
            "or_total": or_total,
            "jb_total": jb_total,
            "extra": extra,
            "mult": mult,
        }

    if args.json:
        print(
            json.dumps(
                {
                    "snapshot": snapshot,
                    "markup_rate": markup_rate,
                    "relay_register": counts,
                    "audit": calc,
                    "compare_url": "https://jarbird.com/compare/",
                },
                indent=2,
            )
        )
        return 0

    use_color = (
        not args.no_color
        and not args.plain
        and sys.stdout.isatty()
        and os.environ.get("NO_COLOR") is None
    )
    print(render_receipt(snapshot, markup_rate, counts, catalogue, calc, Style(use_color), plain=args.plain))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
