# beBee Public Read-Only Endpoints & MCP Tools

All endpoints below are public, read-only, require no API key, and publish aggregate benchmarks under `CC BY 4.0`.

## Core URLs

| Surface | URL |
|---|---|
| Remote MCP (Streamable HTTP) | `https://bebee.com/mcp` |
| AI Apps Hub | `https://bebee.com/ai-apps` |
| OpenAPI 3.1 spec | `https://bebee.com/api/ai/openapi.json` |
| CC BY 4.0 DataCatalog | `https://bebee.com/api/ai/datasets/index.json` |
| NLWeb ask endpoint | `https://bebee.com/api/nlweb/ask` |
| Global Salary & Skills Index 2026 | `https://bebee.com/us/research/global-salary-skills-index-2026` |
| Docs & manifests (MIT) | `https://github.com/jcamara-oink/bebee-mcp-docs` |

## 13 Read-Only MCP Tools

1. `get_salary_benchmark` — Annual p10–p90 salary percentiles (local currency & USD) by country, occupation, and optional city.
2. `compare_city_purchasing_power` — Cost-of-living index, salary multiplier, and relative purchasing power between cities.
3. `get_skill_salary_premium` — Salary premium %, YoY growth trend, and average USD pay for a skill.
4. `build_job_search_action` — Canonical job search deep-link across 99 supported markets.
5. `find_local_service_action` — Canonical local services directory and quote-request deep-links.
6. `get_country_labor_hub` — Directory of public labor-market hubs and grounding endpoints for a country.
7. `calculate_take_home_salary` — Illustrative annual net pay modeling from gross pay or benchmark.
8. `get_ats_resume_readiness_guide` — Resume formatting checks paired with published skill premiums.
9. `compare_countries_salary_power` — Nominal USD benchmark ratio between destination and origin markets.
10. `get_in_demand_skills_by_country` — Global demand scores matched to occupations with local pay estimates.
11. `compare_cost_of_living_and_pay` — Estimated USD base salaries adjusted for national cost of living.
12. `get_industry_hiring_snapshot` — Static occupation coverage and skill demand indicators (not live vacancy counts).
13. `get_career_transition_roadmap` — Prioritized skills, pay estimates, and ATS review for a target occupation.

## Disclosures

- Benchmarks are static/modeled estimates; missing countries or occupations return no inferred value.
- Take-home pay figures use illustrative deductions only and are not tax or legal advice.
