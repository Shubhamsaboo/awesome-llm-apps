# ♾️ Self-Improving Agent Skills 

Automatically optimize your agent skills using a multi-agent system built with **Google ADK (Agent Development Kit)** and **Gemini**. Upload a skill, let the agents generate test scenarios and evaluation criteria, then watch as three specialized ADK agents collaborate to improve your skill through iterative optimization.

<img width="960" height="718" alt="Screenshot 2026-04-12 at 7 26 04 PM" src="https://github.com/user-attachments/assets/35a31f1a-398d-4797-a5d8-de538b4391e5" />


## How It Works

This app implements an automated skill improvement loop inspired by Karpathy's autoresearch methodology, powered by a team of ADK agents:

1. **Upload**: Drop in your skill folder (following [agentskills.io](https://agentskills.io) spec)
2. **Configure**: The Executor agent generates test scenarios and evaluation criteria. Edit, add, or regenerate as needed
3. **Optimize**: Three ADK agents collaborate — one executes and scores, one diagnoses failures, one applies fixes
4. **Results**: Download your improved skill with a detailed changelog

### The ADK Agent Team

| Agent | Role | What It Does |
|-------|------|-------------|
| **Executor** | Skill Runner & Scorer | Executes the skill against test scenarios, scores outputs against evaluation criteria, and generates initial test scenarios during analysis |
| **Analyst** | Failure Diagnostician | Examines failed evaluations, identifies root causes, and recommends a mutation strategy. Uses Pydantic `output_schema` for guaranteed structured JSON |
| **Mutator** | Prompt Editor | Makes exactly ONE targeted change to the skill prompt based on the analyst's diagnosis. Uses Pydantic `output_schema` for guaranteed structured JSON |

### The Optimization Loop

- The **Executor** agent runs the skill against all test scenarios
- The **Executor** then scores each output against binary yes/no evaluation criteria
- The **Analyst** agent diagnoses failure patterns and picks a strategy (`add_example`, `add_constraint`, `restructure`, or `add_edge_case`)
- The **Mutator** agent applies ONE surgical fix to the skill prompt
- The **Executor** re-runs and re-scores the modified skill
- Changes are kept if the score improves, reverted if not
- Repeats until the target pass rate is reached or max rounds hit

## Architecture

```
self-improving-agent-skills/
├── backend/                 # FastAPI server + ADK optimization engine
│   ├── app.py              # REST API endpoints + SSE streaming
│   ├── adk_optimizer.py    # Multi-agent optimizer (Executor, Analyst, Mutator)
│   └── requirements.txt
├── frontend/               # Next.js + React + Tailwind
│   ├── src/
│   │   ├── app/            # Main page + layout
│   │   └── components/     # Upload, Config, Running, Results steps
│   ├── package.json
│   └── *.config.ts
│   ├── code-reviewer/
│   └── content-writer/
└── README.md
```

## Tech Stack

- **Backend**: Python 3.10+, FastAPI, Google ADK, Pydantic
- **Frontend**: Next.js 15, React 19, Tailwind CSS v4, Recharts
- **AI**: Google ADK multi-agent system with Gemini (`gemini-3.8-flash` by default; pick another model in the UI or set `GEMINI_MODEL`) — structured output via `output_schema` on Analyst and Mutator agents
- **Real-time**: Server-Sent Events (SSE) for live optimization progress

## Quick Start

### Backend Setup

```bash
cd backend

# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Run server
python app.py
# Server runs on http://localhost:8891
```

### Frontend Setup

In a second terminal, start from the same project directory.

```bash
cd frontend

# Install dependencies
npm install

# Run development server
npm run dev
# App runs on http://localhost:3000
```

### Usage

1. Get a Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey)
2. Open http://localhost:3000
3. Upload a skill folder as a .zip file (or try an example)
4. Enter your Gemini API key, and optionally the Gemini model to use (the field suggests known-good ids; empty means the server default)
5. Review and edit the generated test scenarios and evaluation criteria
6. Click "Start Optimization" and watch the agents collaborate to improve your skill
7. Download your improved skill when complete

## Skill Format

Skills follow the [agentskills.io](https://agentskills.io) specification:

```
my-skill/
├── SKILL.md           # Required: YAML frontmatter + instructions
├── scripts/           # Optional: executable code
├── references/        # Optional: additional docs
└── assets/            # Optional: templates, resources
```

Example SKILL.md:

```markdown
---
name: my-skill
description: What this skill does and when to use it
license: MIT
metadata:
  author: your-name
  version: "1.0"
---

# My Skill

Your skill instructions here...
```

## Trying it

Zip any skill folder and upload it — for instance this repo's own
[project-graveyard](../project-graveyard/):

```bash
cd agent_skills
zip -r project-graveyard.zip project-graveyard/
```

The app's "examples" picker also lists sibling skills from this repo
automatically — real skills, not toys.

## How the Multi-Agent Optimization Works

### 1. Analysis Phase
The **Executor** agent analyzes your skill and generates:
- 3-4 diverse test scenarios
- 4-6 binary evaluation criteria (yes/no questions)

You can edit, add, or remove scenarios and criteria before optimization begins.

### 2. Baseline Run
The **Executor** agent runs the skill against all scenarios and scores each output against all evaluation criteria. This establishes the starting score.

### 3. Optimization Loop
For each round, the three agents collaborate:
1. **Executor** runs the skill against all test scenarios and scores the outputs
2. **Analyst** examines failures, identifies root cause, and selects a mutation strategy (returns structured JSON via `output_schema`)
3. **Mutator** applies ONE specific change to improve the skill (returns structured JSON via `output_schema`)
4. **Executor** re-runs and re-scores the modified skill
5. Score is compared — keep the change if improved, revert if not
6. Repeat until target pass rate or max rounds reached

### 4. Output
- Improved SKILL.md with all successful changes applied
- Detailed changelog of what changed and why
- Performance comparison (baseline vs final)

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/api/upload` | Upload skill zip file (max 10MB, text files only) |
| `POST` | `/api/upload-files` | Upload multiple files (folder upload) |
| `GET` | `/api/models` | The default Gemini model and suggested alternatives |
| `POST` | `/api/analyze` | Generate scenarios and evals (requires Gemini API key; optional `model`) |
| `POST` | `/api/regenerate` | Regenerate scenarios and evals (optional `model`) |
| `POST` | `/api/update-config` | Save user's selected/edited config |
| `POST` | `/api/start/{session_id}` | Start optimization (optional `model`, `max_rounds`, `min_gain`, `holdout_fraction`) |
| `GET` | `/api/stream/{session_id}` | SSE stream of optimization progress |
| `POST` | `/api/stop/{session_id}` | Stop optimization |
| `GET` | `/api/download/{session_id}` | Download improved skill |
| `GET` | `/api/examples` | List available example skills |
| `POST` | `/api/examples/{name}/load` | Load an example skill |
| `GET` | `/api/status/{session_id}` | Poll-based status endpoint |
| `GET` | `/health` | Health check |

## Configuration

### Backend

Enter your Gemini API key in the web interface. The frontend sends it to the backend on port **8891** with each request that uses Gemini.

The Gemini model is chosen per request: the UI sends the id from its model field, and a request without one runs on the server default. That default is `gemini-3.8-flash`, or whatever `GEMINI_MODEL` is set to when the server starts:

```bash
GEMINI_MODEL=gemini-3.1-pro-preview python app.py
```

Any Gemini model id is accepted; a value that does not look like one is refused with a 400 rather than replaced. `GET /api/models` reports the current default, which the UI shows in the field.

The server runs on port 8891. It listens on this machine only and accepts browser requests from port 3000 on localhost. Set `HOST` and `ALLOWED_ORIGINS` (comma separated) to change that. The API has no sign-in, so put one in front of it before you open it to a network.

Upload limits:
- **10MB** max total upload size
- **1MB** max per file
- **50** max files per upload
- Text files only (`.md`, `.txt`, `.json`, `.yaml`, `.py`, `.js`, `.ts`, etc.)

Sessions expire after **1 hour** automatically.

### Frontend

API key is entered in the UI, stored in component state (not persisted), and sent with each request. The key is passed to the backend which sets `GOOGLE_API_KEY` for ADK agent authentication.

### Optimization Parameters

In `RunningStep.tsx`, adjust `max_rounds` (capped at 50):

```typescript
body: JSON.stringify({
  max_rounds: 20,  // Default: 20, max: 50
}),
```

The model comes from the UI field or `GEMINI_MODEL` (see Configuration above); `DEFAULT_MODEL` in `adk_optimizer.py` is the last resort:

```python
DEFAULT_MODEL = "gemini-3.8-flash"
```

### Optimizer Guards & Pluggable Scorers

`adk_optimizer.py` and `POST /api/start/{session_id}` support additional evaluation guards and custom scoring:

- **Minimum gain threshold (`min_gain`)**: Require a candidate mutation to beat the current best score by at least `min_gain` percentage points (`0.0`–`100.0`, default `0.0`) before keeping it — pass `min_gain` in `POST /api/start/{session_id}` or `optimizer.optimize(..., min_gain=5.0)`.
- **Held-out scenario validation (`holdout` / `holdout_fraction` & `split_holdout`)**: Reserve held-out scenarios that never guide Analyst/Mutator decisions to check generalization. Pass `holdout_fraction` (`[0.0, 1.0)`, deterministic split via `split_holdout(scenarios, holdout_fraction, seed=0)`) to `/api/start/{session_id}` or `optimize(...)`, or pass an explicit `holdout=[...]` list to `optimize(...)`. Results include `holdout` (`baseline`, `final`, `total`, `regressed`, `inconclusive`, `baseline_parse_errors`, `parse_errors`), where `regressed` is `True` when a regression is proven (including on shared clean checks), `False` for clean non-regression, and `None` when parse errors make holdout comparison inconclusive.
- **Parse-error separation (`PARSE_ERROR`, `parse_errors`)**: The judge may reply with `{"results": [...]}` or a bare array. Checks with no usable verdict are counted in `parse_errors` and excluded from `pass_rate`, so noise never counts as a failure. A candidate with more parse errors than the baseline, or whose full score does not beat the baseline by `min_gain`, is not kept (`outcome="inconclusive"`), so the final score is never below the baseline. Unparseable Analyst/Mutator replies mark the round `outcome="skipped"`.
- **Early stops (`stopped_reason`)**: `"parse_errors"` when the baseline has no clean verdicts at all; `"converged"` when the baseline is already 100% (no candidate can beat it). Identical candidates are not re-scored (`outcome="unchanged"`).
- **Holdout split report (`holdout_split`)**: With `holdout_fraction > 0`, results include `requested_fraction`, `effective_fraction`, `train`, `holdout`, and a `warning` when small scenario sets make the effective split differ by more than 10 points (e.g. 3 scenarios at `0.5` holds out 2) or nothing can be held out.
- **Pluggable skill scorers (`Scorer` / `BaseScorer` / `ExecutorScorer`)**: Replace the default LLM-judge `ExecutorScorer` by passing a `BaseScorer` subclass, `Scorer` implementation, or `(skill_md, scenarios, evals) -> dict` callable to `SkillOptimizer(..., scorer=...)` or `optimizer.optimize(..., scorer=...)`. Callable scorer dicts can return aggregate keys like `{"pass_rate": float}` or `{"passed": int, "total": int}`, plus optional `"failures"`, `"per_eval"`, and `"parse_errors"` fields. Results are validated: counts must be non-negative whole numbers, `passed <= total`, and `pass_rate` must match `passed/total` when both are given. `pass_rate` is a percentage in the `0.0`–`100.0` range (the same unit as `min_gain` percentage points).

## Development

### Backend Tests

The tests replace the optimizer with a fake, so they need no API key and make no Gemini calls:

```bash
cd backend
pip install pytest httpx
pytest
```

### Frontend Build

```bash
cd frontend
npm run build
```

### Live Development

Both servers support hot reload. Edit code and see changes immediately.

## Based on Karpathy's Autoresearch

This tool applies Andrej Karpathy's autoresearch methodology (using LLMs to iteratively improve their own prompts) to agent skills. The key insight: rather than manually tweaking prompts, define success criteria and let the AI optimize itself — now powered by a team of specialized ADK agents.

Original concept: [https://github.com/karpathy/autoresearch](https://github.com/karpathy/autoresearch)
