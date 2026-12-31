# Wikipedia Fact-Checking Agent

Verify plain-English claims against live English Wikipedia using [WikiVectors](https://wikivectors.com), returning structured verdicts (`supported`, `contradicted`, or `unverified`) with exact Wikipedia revision permalinks and CC BY-SA 4.0 attribution.

## Features

- **Two verification modes:**
  - `direct` (default when `OPENAI_API_KEY` is unset): calls WikiVectors' typed `/v1/answer` checks endpoint directly with zero extra LLM setup.
  - `agent` (enabled automatically when `OPENAI_API_KEY` is set, or via `--mode agent`): runs a bounded OpenAI tool-calling loop with 4 read-only WikiVectors tools (`search_wikipedia`, `answer_wikipedia`, `get_page_facts`, `check_wikipedia_claims`).
- **Exact revision citations:** every verdict includes Wikipedia `oldid` permalinks and CC BY-SA 4.0 attribution.
- **Safety & hygiene:** Wikipedia passages are treated strictly as untrusted external data, `WIKIVECTORS_BASE_URL` requires `https://` with no embedded credentials, `OPENAI_MODEL` is env-configurable, and execution is bounded by `max_claims` and `max_steps`.
- **Flexible key handling:** accepts `WIKIVECTORS_KEY` (primary) and `WIKIVECTORS_API_KEY` (fallback alias), trimming surrounding quotes and optional `Bearer ` prefixes.
- **Deterministic offline tests:** full `pytest` suite with mocked API boundaries.

## Setup

```bash
git clone https://github.com/Shubhamsaboo/awesome-llm-apps.git
cd awesome-llm-apps/starter_ai_agents/wikipedia_fact_checking_agent
cp .env.example .env
uv sync --dev
```

Set `WIKIVECTORS_KEY` in `.env` (free tier available at [wikivectors.com/account](https://wikivectors.com/account)). Optionally set `OPENAI_API_KEY` and `OPENAI_MODEL` (default: `gpt-4.1-mini`) to enable tool-calling agent mode.

## Usage

Check individual claims (direct mode works with only `WIKIVECTORS_KEY`):

```bash
uv run wikipedia-fact-checker \
  --claim "Ada Lovelace wrote an algorithm for Charles Babbage's Analytical Engine." \
  --claim "Mount Everest is located in South America."
```

Check a bulleted list or file and output JSON:

```bash
uv run wikipedia-fact-checker --file claims.txt --json
```

Run explicitly in OpenAI tool-calling agent mode (requires `OPENAI_API_KEY`):

```bash
uv run wikipedia-fact-checker --mode agent --claim "Python was created by Guido van Rossum."
```

## Testing

Run the offline unit test suite without any API keys:

```bash
uv run pytest -v
```

## Attribution

Wikipedia text returned by WikiVectors is licensed under CC BY-SA 4.0 and cited by exact revision permalink.
