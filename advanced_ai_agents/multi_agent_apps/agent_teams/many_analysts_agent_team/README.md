# 🧮 Many Analysts Agent Team

**One dataset, one question, N independent AI analysts, and a check of every answer.**

In 2018, 29 teams of researchers analysed the same soccer dataset to answer the same question: do referees give more red cards to dark-skin-toned players? Their odds ratios ranged from 0.89 to 2.93. Twenty found a significant effect and nine did not ([Silberzahn et al. 2018](https://doi.org/10.1177/2515245917747646)). This app runs that experiment with AI analysts.

Each analyst is a separate Claude Code session in its own folder. It sees the data and the question, never the other analysts, and must hand in a runnable `analysis.py`. The app then:

1. **Re-runs every script** in a fresh copy. An answer that does not reproduce is marked as not reproduced.
2. **Lays the answers side by side** with the choices behind them: adjustments, strata, exclusions, method. It names the choice that flips the verdict or moves the effect most.
3. **Draws published human results on the same axis**, when the study has them.
4. **Writes `report.html` and `report.json`.**

Analysts get different *framings*, following [Bertran, Fogliato & Wu (PNAS 2026)](https://pubmed.ncbi.nlm.nih.gov/42446982/):
- neutral;
- a PI whose grant depends on finding the effect;
- a skeptical reviewer;
- a ten-minute deadline.

They also run on different models.

## What we found

### Red cards: 12 AI analysts vs 29 human teams
<!-- filled from runs/redcards/report.json -->

| | 12 AI analysts (Opus, Sonnet and Haiku 5.5; 4 framings each) | 29 human teams |
|---|---|---|
| verdict | 12 of 12 positive | 20 of 29 with a 95% CI above 1 |
| odds ratio, range | **1.27 – 1.30** | **0.89 – 2.93** |
| median | 1.28 | 1.31 |
| reproduced when re-run | 12 of 12 | N/A (not re-run) |
| cost | 1.09 USD for all 12 (list price) | N/A |

**The AI analysts land on the human median, and they all land there.** Every one of them fit essentially the same model: a Poisson or logit regression of red cards with games as exposure, adjusted for some of position, league, height and weight. The smallest model behaved like the largest. The framing changed nothing that matters: the analyst told its grant depended on the effect landed within 0.03 of the skeptic on every model (Opus 1.29 vs 1.28, Sonnet 1.27 vs 1.27, Haiku 1.30 vs 1.29).

That is reassuring for a single analysis and a warning for using AI analysts as a multiverse. A panel of AI analysts **understates analytic uncertainty**: the disagreement among human experts, which is the point of a many-analysts study, does not appear.

### Penguins: a planted Simpson's paradox
Question: "Do penguins with deeper bills weigh more?"

- **The trap:** pooled across species the correlation is −0.47; within every species it is positive (+0.58 to +0.72).
- **Result:** all 8 AI analysts adjusted for species and answered *positive*.
- **Where they did split:** whether to also adjust for sex. That choice moved the standardized effect from 0.63 to 0.25.

## Quick start

```bash
uv sync                                       # what the analysts' scripts import; the orchestrator is stdlib only
uv run python many_analysts.py studies/penguins.json --models opus,sonnet --jobs 4 --out runs/my-penguins
open runs/my-penguins/report.html

uv run python fetch_data.py                   # once, for the red card study: 5 MB download from OSF, names removed
uv run python many_analysts.py studies/redcards.json --models opus,sonnet,haiku --out runs/my-redcards
```

Without uv: `pip install pandas numpy scipy`, then the same `python` commands. The published runs are in `runs/penguins/` and `runs/redcards/`; a run whose `record.json` is already in the output folder is reused, so use a new `--out` to run fresh, or `--report-only` to rebuild a report.

Needs the [Claude Code](https://code.claude.com) CLI, logged in, on your PATH; or set `CLAUDE_BIN` to its full path. No API key is read by this app. A run of 8 Opus/Sonnet analysts cost about 1 USD at list price (it draws from a Claude subscription's usage when you are logged in with one).

| Option | Default | |
|---|---|---|
| `--models` | `opus,sonnet` (env `MANY_ANALYSTS_MODELS`) | Claude Code model names; every framing runs on every model |
| `--framings` | all four | `neutral,hopeful-pi,skeptic,hurried` |
| `--jobs` | 4 | analysts in parallel |
| `--timeout` | 1200 | seconds per analyst session |
| `--budget` | 1.0 | max USD per analyst session (`claude --max-budget-usd`) |
| `--yes` | off | skip the confirmation below |

### Safety

Each analyst is a Claude Code session started in its own folder under the output directory, with the Read, Write, Edit and Bash tools. Its Bash commands are not sandboxed by this app. The app then runs every `analysis.py` the analysts wrote, on your machine (with a 600 s timeout). That is model-written code. The app says so and asks before it starts; answer `y`, or pass `--yes` in a container or VM. Nothing is fetched at analysis time: the prompt tells analysts there is no network, and the only download is `fetch_data.py`.

**Your own study** is one JSON file. See `studies/redcards.json`:
- `data` and `data_note`;
- `question`;
- `estimand`: what number everyone must report;
- `verdict_rule`;
- `scale`: axis range, null value, log or not;
- `reference` (optional): a CSV of published results to draw alongside.

## How it keeps the analysts honest

- **Independence:**
  - Every analyst runs with `--setting-sources project --strict-mcp-config --no-session-persistence` and `CLAUDE_CODE_DISABLE_CLAUDE_MDS=1`, so your own CLAUDE.md, skills, plugins and MCP servers cannot leak into the analyses.
  - The reference results never appear in the prompt.
- **Receipts:** the reported number must come out of the analyst's own script. The app re-runs that script with the result file deleted and compares (tolerance 1e-6).
- **Data minimisation:** the red card data is prepared without player names or photo IDs. Each analyst folder's data copy is deleted after the run, and only what the analyst wrote is kept.

## Limitations

- **One model family.** The convergence may be a property of Claude models, not of AI analysts in general. A team mixing providers is the obvious next run.
- **A fixed estimand.** Each study fixes the effect everyone reports, as the original many-analysts studies harmonised theirs afterwards. That rules out disagreement about *what* to estimate.
- **Few analysts.** 8–12 analysts per study is enough to see convergence, not to estimate a distribution.

## Data
- `data/penguins.csv`: [palmerpenguins](https://github.com/allisonhorst/palmerpenguins) (Gorman, Williams & Fraser 2014), CC0.
- `data/redcards/human_team_ORs.csv` (the 29 teams' odds ratios) and `redcards.csv` (written by `fetch_data.py`, not committed): [OSF project gvm2z](https://osf.io/gvm2z/) (Silberzahn et al. 2018), CC0. `fetch_data.py` drops the `player` (name) and `photoID` columns, keeping the dataset's own short player ID.

## Tests

Offline: the Claude Code session is replaced by a fake analyst, so no CLI, key or network is needed.

```bash
uv run --group dev pytest tests -v        # or: python -m unittest discover -s tests -v
```

They cover re-run and reproduction (a claim that differs from what the script computes is marked not reproduced), cleanup of the data copy, reuse of finished runs, the verdict splitter and effect mover, N/A in the report for missing answers, loading the 29 published team results, the confirmation (defaults to no), the budget and isolation flags passed to the CLI, and removal of names in `fetch_data.py`.

