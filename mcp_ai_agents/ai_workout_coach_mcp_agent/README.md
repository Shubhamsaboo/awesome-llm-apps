# AI Workout Coach MCP Agent

An AI workout coach backed by [MoveKit's keyless remote MCP server](https://movekit.com/mcp/catalog) (hundreds of looping 3D H.264 MP4 exercises from MoveKit's growing catalog, muscle taxonomy, equipment tags, and form cues) combined with deterministic muscle-balance verification.

No MoveKit API key or account is required. You can list tools, audit an existing routine, or generate a balanced workout split immediately with `--no-llm`, or pass a natural-language prompt with `OPENAI_API_KEY` to let the model plan and verify routines over live MCP tools.

## Features

- **Keyless Streamable HTTP MCP client**: Connects directly to `https://movekit.com/mcp/catalog` using the official Python `mcp` SDK (`search_exercises`, `get_exercise`, `get_exercise_cues`, `list_filters`, `find_alternatives`, `check_coverage`).
- **Deterministic muscle-balance auditor**: Pure-Python module (`balance.py`) checks push/pull set ratios, anterior vs. posterior leg coverage, and weighted muscle volume (primary and secondary hits) before finalizing a plan.
- **OpenAI function-calling loop with bounded tool budget**: Exposes live MoveKit MCP tools plus the local `analyze_workout_balance` tool to any OpenAI-compatible model (`OPENAI_MODEL` env-configurable, default `gpt-4o-mini`).
- **Offline deterministic tests**: Full `pytest` suite mocking both MCP and OpenAI boundaries with zero network calls.

## Architecture

- `mcp_client.py`: Streamable HTTP MCP session manager and typed MoveKit catalog tool wrappers.
- `balance.py`: Workout split templates, weighted muscle-volume calculator, push/pull and lower-body imbalance detector, and Markdown renderer.
- `agent.py`: Keyless deterministic routine builder, routine balance auditor, and bounded OpenAI tool-calling loop.
- `cli.py`: Command-line interface supporting `--list-tools`, `--no-llm`, `--check-balance`, `--json`, and natural-language coaching prompts.
- `tests/test_workout_coach.py`: Deterministic offline unit tests.

## Prerequisites

- Python 3.11+
- [uv](https://docs.astral.sh/uv/)
- Optional: an `OPENAI_API_KEY` for natural-language LLM coaching mode (not needed for `--list-tools`, `--no-llm`, or `--check-balance`)

## Setup

```bash
cd mcp_ai_agents/ai_workout_coach_mcp_agent
uv sync
cp .env.example .env
```

Edit `.env` to add your `OPENAI_API_KEY` if you want LLM coaching mode. Model selection is configurable via `OPENAI_MODEL` (default: `gpt-4o-mini`) and `OPENAI_BASE_URL`.

## Usage

### 1. Discover live MoveKit MCP tools (zero API keys)

```bash
uv run python cli.py --list-tools
```

### 2. Build a balanced routine directly from MoveKit MCP (zero API keys)

```bash
uv run python cli.py --no-llm --split push-pull-legs --equipment Dumbbell
```

Supported splits: `push-pull-legs`, `upper-lower`, `full-body`. Add `--json` for structured output.

### 3. Audit an existing exercise list for muscle balance (zero API keys)

```bash
uv run python cli.py --check-balance "Barbell Bench Press, Dumbbell Shoulder Press, Tricep Pushdown" --equipment Dumbbell
```

### 4. Run the OpenAI + MoveKit MCP coach

```bash
export OPENAI_API_KEY="your-openai-api-key"
uv run python cli.py "Build a 3-day dumbbell push pull legs plan focused on hypertrophy and verify muscle balance"
```

## Testing

Run the deterministic offline unit test suite (no API keys or network required):

```bash
uv run pytest -v
```

## Notes

- Public exercise preview links returned by `https://movekit.com/mcp/catalog` are watermarked looping H.264 MP4 previews intended for development and evaluation.
- Generated workout plans are for educational and fitness-planning purposes and are not medical advice.
