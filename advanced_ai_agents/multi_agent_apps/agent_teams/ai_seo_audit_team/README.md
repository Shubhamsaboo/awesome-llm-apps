# 🔍 AI SEO Audit Team

### 🎓 FREE Step-by-Step Tutorial 
**👉 [Click here to follow our complete step-by-step tutorial](https://www.theunwindai.com/p/build-an-ai-seo-audit-team-with-gemini) and learn how to build this AI SEO Audit Team from scratch with detailed code walkthroughs, explanations, and best practices.**

The **AI SEO Audit Team** is an autonomous, multi-agent workflow built with Google ADK. It takes a webpage URL, crawls the live page, researches real-time SERP competition, and produces a polished, prioritized SEO optimization report. The app uses **Firecrawl via MCP (Model Context Protocol)** for accurate page scraping and Google's Gemini 3.5 Flash-Lite for analysis and reporting.

## Features

- **End-to-End On-Page SEO Evaluation**
  - Automated crawl of any public URL (Firecrawl MCP)
  - Structured audit of titles, headings, content depth, internal/external links, and technical signals
- **Competitive SERP Intelligence**
  - Google Search research for the inferred primary keyword
  - Analysis of top competitors, content formats, title patterns, and common questions
- **Actionable Recommendations**
  - Prioritized optimization roadmap with rationale and expected impact
  - Keyword strategy, schema opportunities, internal linking ideas, and measurement plan
  - Clean Markdown report ready for stakeholders or ticket creation
- **ADK Dev UI Integration**
  - Trace view of each agent step (crawl → SERP → report)
  - Easy environment variable management through `.env`

## Agent Workflow

| Step | Agent | Responsibilities |
| --- | --- | --- |
| 1 | **Page Auditor Agent** | Calls `firecrawl_scrape`, inspects page structure, summarizes technical/content signals, and infers target keywords. |
| 2 | **Serp Analyst Agent** | Searches for the primary keyword from the page audit and summarizes patterns in the returned results. |
| 3 | **Optimization Advisor Agent** | Combines audit + SERP insights into a Markdown report with clear priorities and next steps. |

All agents run sequentially using ADK’s `SequentialAgent`, passing state between stages via the shared session.

## Run locally

Use Python 3.11 or newer and Node.js with `npx`. From the repository root, set up an isolated environment.

```bash
cd advanced_ai_agents/multi_agent_apps/agent_teams/ai_seo_audit_team
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

The Google ADK MCP extra installs the Python integration. The first scrape starts the Firecrawl MCP server through `npx`.

Set the following variables in your shell or a local `.env` file inside `ai_seo_audit_team`. Keep your keys out of version control.

| Variable | Purpose |
| --- | --- |
| `GOOGLE_API_KEY` | Gemini and Google Search |
| `FIRECRAWL_API_KEY` | [Firecrawl](https://firecrawl.dev/app/api-keys) page scraping |
| `GEMINI_MODEL` | Optional override for all agents. Defaults to `gemini-3.5-flash-lite`. |

Launch ADK from the parent directory.

```bash
cd ..
adk web
```

Select **ai_seo_audit_team** and try `Audit https://theunwindai.com`. Use a fresh session for each public URL. Live runs use provider credits.

In the trace, the auditor saves `page_audit`. The analyst reads its primary keyword and saves `serp_analysis`. The advisor receives both results and writes a Markdown report. Search coverage varies. The returned sources are a sample.

## Offline checks

From `ai_seo_audit_team` with the environment active, run the tests without API keys.

```bash
python -m pip install pytest
python -m pytest -q
```

The tests run a local MCP server and simulate model and search responses. They check tool filtering, the keyword sent to search and the evidence passed to the final agent.
