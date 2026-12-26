---
name: cross-border-contract-scoping
description: Deterministic offline scoping and statutory red-line checker for cross-border B2B contracts across eight jurisdictions (Germany, Singapore, Thailand, Vietnam, Malaysia, Indonesia, Philippines, and the United States). Verifies mandatory local rules such as German HGB § 89b distributor indemnity, BGB § 307 liability-cap control, AÜG § 1(1b) and Vietnam Labour Code Art. 53(1) EOR duration caps, multi-jurisdiction data breach notification clocks (GDPR, Thailand PDPA, Indonesia UU PDP, Malaysia PDPA, Singapore PDPA), benchmark arbitration fee tiers (SIAC, HKIAC, ICC, DIS), and Incoterms 2020 mode mismatches using bundled structured data. Use when scoping cross-border distribution, MSA, DPA, NDA, or EOR agreements, checking data breach deadlines, comparing arbitration costs, or reviewing Incoterms clauses to prevent statute and fee hallucinations.
license: Apache-2.0
metadata:
  author: Orbid Legal
  version: "1.0.0"
  source: https://github.com/Shubhamsaboo/awesome-llm-apps
compatibility: Python 3 stdlib only, offline, no network access. Reads only the bundled references/benchmark_snapshot.json file (or an explicit local file via --data / --file).
---

# Cross-Border Contract Scoping

Run deterministic checks against verified statutory data before drafting or summarizing cross-border B2B contract terms. Do not rely on model memory for statutory caps, breach clocks, arbitration fee tiers, or Incoterms rules.

**Scope notice:** Outputs are commercial scoping references grounded in public statutory sources, not legal advice. Orbid Legal (Galaxias Inc.) is not a law firm. Always flag mandatory-law items for confirmation by qualified local counsel.

## Rules

1. **Query the script before stating a statutory figure.** Run `scripts/scope_check.py` for EOR caps, severance benchmarks, breach deadlines, arbitration fees, Incoterms rules, and red-line screening.
2. **Never turn `N/A` into `0`.** When the dataset returns `null` / `N/A` (for example, HKIAC 2024 fixed USD tribunal totals), report `N/A` with the reason. Report `0` only for a verified zero (for example, DIS filing fee).
3. **Never extrapolate out-of-range figures.** The arbitration benchmark covers USD 1,000,000 only; the script refuses other `--amount-usd` values rather than inventing fee tiers.
4. **Distinguish breach-clock triggers.** Singapore PDPA is the end of the third calendar day *after determination day* (including weekends), not 72 hours from awareness. Pass `--determined-at` whenever a determination timestamp is known.
5. **Load deep references on demand.** Read `references/statutory-red-lines.md` for statute summaries and official citations, and `references/sources.md` for dataset provenance and manual refresh notes.

## Commands

All commands run offline and accept `--json` for structured output and `--data <path>` to use a newer local copy of `benchmark/data.json`:

```bash
# 1. Verified statutes, EOR limits, severance benchmark, and official URLs
python3 scripts/scope_check.py country germany --contract-type distribution

# 2. Multi-jurisdiction data breach notification deadlines
python3 scripts/scope_check.py breach-deadline \
  --jurisdictions eu_gdpr,sg_pdpa,th_pdpa,id_uupdp,my_pdpa \
  --aware-at 2026-06-15T09:00:00Z \
  --determined-at 2026-06-16T14:00:00Z

# 3. Arbitration fee-tier comparison (fixed USD 1,000,000 baseline)
python3 scripts/scope_check.py arbitration --institutions siac,hkiac,icc,dis

# 4. Incoterms 2020 allocation and transport-mode validation
python3 scripts/scope_check.py incoterm FOB --mode air

# 5. Deterministic statutory red-line scan of a draft or deal scope
python3 scripts/scope_check.py scan \
  --jurisdiction germany \
  --contract-type distribution \
  --eor-months 24 \
  --incoterm FOB \
  --mode air \
  --text "Distributor waives all HGB 89b goodwill indemnity and liability is capped at 12 months of fees."
```

## Workflow

1. Identify target jurisdiction(s), contract type, and any numeric inputs (awareness/determination timestamps, EOR duration, Incoterm + transport mode).
2. Run the matching `scripts/scope_check.py` subcommand(s) with `--json` when summarizing multiple rules.
3. Report every finding with its `ruleId`, `statute`, and `remediation`, copying figures and `N/A` values verbatim from script output.
4. Note what the deterministic checker does **not** cover (negotiation nuances, entity-specific licenses, tax treaties, non-baseline dispute amounts, or unmodeled jurisdictions) and list items requiring local counsel review.

## Bundled Files

- `scripts/scope_check.py` — offline Python 3 stdlib CLI with five subcommands (`country`, `breach-deadline`, `arbitration`, `incoterm`, `scan`).
- `references/benchmark_snapshot.json` — verified snapshot of the open benchmark dataset (generated 2026-12-08).
- `references/statutory-red-lines.md` — concise statute-by-statute reference with official government and institution links.
- `references/sources.md` — provenance, schema overview, and MIT dataset attribution.
