# Data Sources & Attribution

## Licensing

- **Skill code & documentation (`SKILL.md`, `README.md`, `scripts/`, `references/*.md`):** Apache License 2.0, matching the `Shubhamsaboo/awesome-llm-apps` repository license.
- **Bundled dataset snapshot (`references/benchmark_snapshot.json`):** MIT License, sourced unmodified from the open dataset maintained by Orbid Legal:
  - Repository: `https://github.com/orbidlegal/cross-border-legal-playbooks`
  - Public JSON endpoint (no authentication): `https://orbidlegal.com/benchmark/data.json`
  - Canonical benchmark page: `https://orbidlegal.com/benchmark`
  - Snapshot `generatedAt`: `2026-12-08`

## Snapshot Schema (`benchmark_snapshot.json`)

Top-level keys validated by `scripts/scope_check.py`:

| Key | Type | Purpose |
|---|---|---|
| `generatedAt` | string (ISO date) | Snapshot generation date (`2026-12-08`). |
| `canonicalUrl` | string | Canonical public benchmark URL. |
| `disputeAmountUsd` | integer | Fixed dispute baseline (`1000000`) for arbitration fee rows. |
| `countries` | array (8 entries) | Jurisdiction-level EOR caps, core-role restriction flags, 5-year redundancy severance benchmarks, key statutes, coverage counts, and official primary source links. |
| `breachDeadlines` | array (5 entries) | Notification authority, statute citation, `windowType`, `hoursFromAwareness`, and IANA `timeZone`. |
| `arbitrationRows` | array (4 entries) | Filing fee, sole/three-tribunal USD estimates (`null` = unfixed/`N/A`, `0` = verified zero), expedited thresholds, and China interim measures eligibility. |
| `incoterms` | array (11 entries) | Incoterms 2020 code, `transportClass` (`any_mode` / `sea_only`), export/import clearance owner, and mandatory insurance floor. |

## Refreshing the Snapshot Manually

`scripts/scope_check.py` never makes network requests. To test against a newer dataset without editing the skill folder, download `https://orbidlegal.com/benchmark/data.json` to a local path and pass `--data <local-file.json>`.

## Disclaimer

This dataset and tooling are provided for commercial planning and deterministic verification research only. They do **not** constitute legal advice, and Orbid Legal (Galaxias Inc.) is not a law firm. Statutes, fee schedules, and filing channels change over time; confirm time-sensitive requirements against official primary sources and qualified local counsel.
