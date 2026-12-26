# Cross-Border Contract Scoping

A deterministic, offline agent skill for scoping cross-border B2B contracts and catching common statutory red-line mistakes before drafting or negotiation review.

LLMs routinely misstate mandatory local rules: treating German B2B liability caps as enforceable without AGB carve-outs, confusing Singapore's 3-calendar-day post-determination breach clock with GDPR's 72-hour awareness window, pairing sea-only Incoterms (`FOB`, `CIF`) with air freight, or inventing arbitration fee totals. This skill replaces memory guesses with a zero-dependency Python 3 CLI backed by a bundled open dataset snapshot.

> **Disclaimer:** All outputs are commercial scoping references compiled from public statutory sources — **not legal advice**. Orbid Legal (Galaxias Inc.) is not a law firm. Always confirm transaction-specific obligations, exemptions, and current thresholds with qualified local counsel.

## What It Checks

- **Jurisdiction baseline (`country`)** — verified statutes, EOR duration caps, core-role EOR restrictions, 5-year redundancy severance benchmarks, and official primary source URLs across 8 jurisdictions (`germany`, `singapore`, `thailand`, `vietnam`, `malaysia`, `indonesia`, `philippines`, `united-states`).
- **Data breach clocks (`breach-deadline`)** — exact UTC and local notification deadlines for `eu_gdpr`, `th_pdpa`, `id_uupdp`, `my_pdpa`, and `sg_pdpa`, explicitly distinguishing 72-hour awareness windows from Singapore's 3-calendar-day post-determination statutory clock.
- **Arbitration fee tiers (`arbitration`)** — benchmark filing, sole-arbitrator, and three-member tribunal totals at USD 1,000,000 for `siac`, `hkiac`, `icc`, and `dis`. Prints `N/A` when no fixed USD estimate is published (never `0`) and refuses non-baseline amounts rather than extrapolating.
- **Incoterms 2020 (`incoterm`)** — transport class, export/import clearance owner, mandatory insurance floor (`icc_a_min`, `icc_c_min`, `none`), sea-only mode mismatches, and `EXW`/`DDP` clearance warnings.
- **Clause & scope scanner (`scan`)** — deterministic rule checks for German HGB § 89b, BGB § 307, EU VBER 2022/720, AÜG § 1(1b), Vietnam Labour Code Art. 53(1), Indonesia Law No. 24 of 2009 / EOR core roles, Philippines DOLE DO 174, Singapore PDPA clock errors, US/California Civil Code § 1668, and Incoterms mismatches.

## Install

```bash
npx skills add https://github.com/Shubhamsaboo/awesome-llm-apps/tree/main/agent_skills/cross-border-contract-scoping
```

Requires Python 3.9+ (stdlib only, no third-party packages, no network access, no API keys).

## Quick Start

```bash
cd agent_skills/cross-border-contract-scoping

python3 scripts/scope_check.py country germany --contract-type distribution
python3 scripts/scope_check.py breach-deadline --jurisdictions eu_gdpr,sg_pdpa --aware-at 2026-06-15T09:00:00Z --determined-at 2026-06-16T14:00:00Z
python3 scripts/scope_check.py arbitration
python3 scripts/scope_check.py incoterm CIP --mode air
python3 scripts/scope_check.py scan --jurisdiction vietnam --contract-type eor --eor-months 18
```

Pass `--json` for machine-readable output, or `--data /path/to/data.json` to run against a locally downloaded newer snapshot.

## Data Provenance & License

- Skill code and documentation in this directory are licensed under **Apache-2.0** (matching this repository).
- The bundled `references/benchmark_snapshot.json` snapshot (generated `2026-12-08`) is sourced from the MIT-licensed open dataset at [`orbidlegal/cross-border-legal-playbooks`](https://github.com/orbidlegal/cross-border-legal-playbooks) and [`https://orbidlegal.com/benchmark/data.json`](https://orbidlegal.com/benchmark/data.json). See [`references/sources.md`](references/sources.md) for full attribution and schema details.

## Tests

From the repository root:

```bash
python3 agent_skills/evals/cross-border-contract-scoping/test_scope_check.py
python3 agent_skills/evals/tools/skill_lint.py agent_skills/cross-border-contract-scoping --strict
python3 agent_skills/evals/tools/skill_scanner.py agent_skills/cross-border-contract-scoping
python3 agent_skills/evals/tools/run_trigger_evals.py
python3 agent_skills/evals/tools/registry_lint.py --check
```
