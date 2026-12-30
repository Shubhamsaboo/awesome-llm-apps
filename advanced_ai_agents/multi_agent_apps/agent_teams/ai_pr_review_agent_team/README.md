# 🔍 AI PR Review Agent Team

A team of three Google ADK agents that reviews a repo's newest pull requests every week. A
Product Manager hands the review to an Engineer, the Engineer clones and tests every PR on its
own computer, and a Reporter writes the results down. You get a review board in chat with three
lanes: **Ready to merge**, **Needs a look** and **Couldn't test**.

The team runs on **Gemini 4 Neon** and lives in [OpenBot](https://open.bot), an open-source app
where AI agents work as Bots with their own computer, apps and handoffs. OpenBot gives the
Engineer the computer it tests on, lets the Product Manager message the other two Bots, and draws
the board. You can also run the agents on their own and talk to them over
[AG-UI](https://github.com/ag-ui-protocol/ag-ui).

<!-- Demo video: drag the MP4 into the GitHub PR description to get a user-attachments URL, then paste it on the next line. -->

**[⬇️ Get OpenBot](https://open.bot)** · **[Open OpenBot in your browser](https://my.open.bot)** · [Bring your own Google ADK agent to OpenBot](https://open.bot/guides/google-adk-agents-openbot)

## Features

- **Three Bots, one job each.** The Product Manager runs the team, the Engineer tests, the
  Reporter documents. None of them can comment on, approve or change anything on GitHub.
- **Real tests, not a read of the diff.** For each PR the Engineer clones the branch and runs
  what fits the files it touches: install, compile, `pytest`, a 40 second start for a Streamlit
  app, an npm or pnpm install with the app's test, build and type check scripts, or a link
  check for docs.
- **Most important PRs first.** Security, regression and bug fixes come before other fixes and
  new apps.
- **Fair verdicts.** PASS, FAIL or BLOCKED. FAIL means the PR broke something; a check that fails
  outside the PR's files while CI is green is BLOCKED.
- **Results you can share.** A review board in chat, a sheet artifact, and a Notion page.
- **Runs every week.** Ask the Product Manager to run it weekly and it sets a routine for Sunday
  night.

## How it works

```
 You: "Run this week's PR review."
        │
        ▼
 Product Manager ── "Review this week's PRs." ──▶ Engineer
        │                                           │ list_week_prs, then for each PR:
        │                                           │ get_pr → clone and test on its
        │◀──── wait_for_review (all verdicts) ──────┘ computer → record_verdict
        │
        ├── one line per PR ──▶ Reporter: sheet artifact + Notion page
        ▼
 Review board in chat: Ready to merge · Needs a look · Couldn't test
```

1. The Product Manager calls `start_review` for a review id, sends the Engineer one message,
   "Review this week's PRs. Review id: <id>.", and calls `wait_for_review` with that id.
2. The Engineer calls `list_week_prs` (open, non-draft PRs updated in the last `PR_DAYS` days, top
   `PR_LIMIT` by priority), then for each PR calls `get_pr`, tests it on its computer, deletes the
   clone and calls `record_verdict`. At the end it calls `mark_review_done`. If a GitHub call
   fails, the tool returns the error instead of stopping the run, and the Engineer marks that PR
   BLOCKED and moves on. `get_pr` shows the first 60 paths, but uses every file to identify the
   areas touched. It reads up to 30 pages each of files and CI check runs (100 per page) and
   returns an error if it cannot cover the full list.
3. `wait_for_review` returns every verdict, or after 50 minutes the verdicts so far and the PRs
   still pending. The Product Manager sends them to the Reporter, then calls `pr_board_ui` and
   OpenBot's `generateSandboxedUi` to draw the board.

Handoffs between Bots in OpenBot are one-way, so the Engineer writes verdicts into shared memory on
the server (`verdicts.py`) and the Product Manager waits on it. That is why the three agents run in
one process. Each review keeps its verdicts under its own id, so two reviews at once never mix.

| Bot | Path | Tools |
|---|---|---|
| Product Manager | `/product-manager` | `start_review`, `wait_for_review`, `pr_board_ui`, OpenBot's `message_bot` and `generateSandboxedUi` |
| Engineer | `/engineer` | `list_week_prs`, `get_pr`, `record_verdict`, `mark_review_done`, OpenBot's computer |
| Reporter | `/reporter` | OpenBot's sheet artifacts and Notion app |

The instructions for each Bot are in [`src/pr_review/roles.py`](src/pr_review/roles.py).

## Requirements

- [OpenBot](https://open.bot): OpenBot Desktop to run the agents on your laptop, or OpenBot in the
  browser once they are deployed
- Python 3.12 or 3.13 and [uv](https://docs.astral.sh/uv/)
- Gemini access: a [Gemini API key](https://aistudio.google.com/apikey), or a Google Cloud
  project with the Agent Platform (Vertex AI) API on
- Recommended: a `GITHUB_TOKEN` to raise the GitHub API rate limit (all GitHub calls only read)

## Quick start with OpenBot

### 1. Start the agents

```bash
git clone https://github.com/Shubhamsaboo/awesome-llm-apps.git
cd awesome-llm-apps/advanced_ai_agents/multi_agent_apps/agent_teams/ai_pr_review_agent_team
cp .env.example .env
```

In `.env`:

- Set `OPENBOT_AGENT_KEY` to a long random string (`openssl rand -hex 32`). It works like a
  password: every request must carry it, and OpenBot sends it for you.
- For a Gemini API key, delete the three `GOOGLE_` lines and set `GEMINI_API_KEY`. For Google
  Cloud, set `GOOGLE_CLOUD_PROJECT` and run `gcloud auth application-default login`.
- Set `PR_REPO` to the repo you want reviewed, as `owner/name`. It defaults to this one.

```bash
uv sync
set -a; . ./.env; set +a
uv run uvicorn pr_review.server:app --port 8000
curl localhost:8000/health
```

Your base link is `http://localhost:8000`. OpenBot Desktop can reach it; OpenBot in the browser
cannot reach your laptop, so deploy first if you want to use the browser (see
[Deploy to Cloud Run](#deploy-to-cloud-run)).

### 2. Add the three Bots in OpenBot

In OpenBot, go to **Bots > New Bot > Bring your own agent > Google ADK**, three times:

| Name | URL |
|---|---|
| Product Manager | `<base link>/product-manager` |
| Engineer | `<base link>/engineer` |
| Reporter | `<base link>/reporter` |

In each Bot's **Key** field, enter `Bearer ` followed by your `OPENBOT_AGENT_KEY`. Keep the names
Engineer and Reporter: the Product Manager finds the other Bots by name.

### 3. Connect them

1. Open the Product Manager's **Setup** page and add the Engineer and the Reporter under **Bots it
   can ask**.
2. In **Apps**, connect Notion so the Reporter can save its page (optional; without it you still
   get the board and the sheet).
3. In **Settings > Approvals > Ask before**, choose **Risky changes**. With a stricter setting,
   every handoff between Bots waits for your click.

### 4. Run it

Open a chat with the Product Manager and send:

> Run this week's PR review.

A review of 10 PRs takes about 10 minutes. To run it every week, ask the Product Manager to
"run this weekly".

## Deploy to Cloud Run

You need the `gcloud` CLI, a Google Cloud project with billing on, and `OPENBOT_AGENT_KEY` set in
`.env`.

```bash
gcloud auth login
PROJECT=your-project-id PR_REPO=Shubhamsaboo/awesome-llm-apps PR_LIMIT=10 ./deploy.sh
```

The script turns on the APIs it needs, creates a service account with `roles/aiplatform.user` so
Gemini needs no key, stores the Bot Key in Secret Manager, and deploys one service that serves all
three Bots. It prints the service URL: that is your base link. Keep it at one instance; the Bots
share the review in memory.

## Run without OpenBot

The server speaks [AG-UI](https://github.com/ag-ui-protocol/ag-ui), so any AG-UI client can talk to
each Bot (send `Authorization: Bearer <OPENBOT_AGENT_KEY>`). The Engineer's tools also work on
their own, for example:

```bash
uv run python -c "from pr_review.github import list_week_prs; print(list_week_prs(limit=3))"
```

The full review needs what OpenBot provides: a computer for the Engineer to test on, handoffs
between Bots, and the board in chat.

## Settings

| Variable | Default | What it does |
|---|---|---|
| `OPENBOT_AGENT_KEY` | required | The Bot Key. The server refuses to start without it. |
| `ADK_MODEL` | `gemini-4-neon` | The model. Any Gemini model id works; `openai/<model>` goes through LiteLLM and needs `OPENAI_API_KEY`. |
| `GEMINI_API_KEY` | none | Use a Gemini API key. |
| `GOOGLE_GENAI_USE_ENTERPRISE`, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION` | `true`, none, `global` | Use Gemini through Google Cloud Agent Platform with your Google credentials, no key. |
| `PR_REPO` | `Shubhamsaboo/awesome-llm-apps` | The repo to review, as `owner/name`. |
| `PR_LIMIT` | `10` | The most PRs in one review. |
| `PR_DAYS` | `7` | Look at PRs updated in the last N days. |
| `GITHUB_TOKEN` | none | Raises the GitHub API rate limit. Recommended: without it GitHub allows 60 requests an hour. `deploy.sh` stores it in Secret Manager. |
| `DEBUG_RUNS` | `false` | Logs what OpenBot sends on each run. |

## Tests

```bash
uv run pytest -q
```

The tests run offline: GitHub, the model and OpenBot are mocked.

## Project structure

```
ai_pr_review_agent_team/
├── src/pr_review/
│   ├── server.py      # FastAPI app: one AG-UI endpoint per Bot, Bot Key check, /health
│   ├── agents.py      # Builds each Bot with Google ADK and its tools
│   ├── roles.py       # Instructions for the Product Manager, Engineer and Reporter
│   ├── github.py      # Read-only GitHub lookups: this week's PRs, one PR's files and CI
│   ├── verdicts.py    # Shared verdicts and the Product Manager's wait
│   ├── board_ui.py    # Builds the review board for generateSandboxedUi
│   ├── board/         # Board HTML, CSS and JS
│   ├── openbot.py     # Adapts OpenBot's messages for ADK
│   └── security.py    # Bot Key check
├── tests/             # Offline tests
├── deploy.sh          # Deploy to Cloud Run
├── Dockerfile
├── .env.example
└── pyproject.toml
```

## Built with

- [Google ADK](https://google.github.io/adk-docs/) and [Gemini](https://ai.google.dev/)
- [AG-UI](https://github.com/ag-ui-protocol/ag-ui) through [`ag-ui-adk`](https://pypi.org/project/ag-ui-adk/)
- [OpenBot](https://open.bot) by [CopilotKit](https://github.com/CopilotKit/OpenBot)
