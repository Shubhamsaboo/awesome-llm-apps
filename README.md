<a name="top"></a>
<h1 align="center">
  <a href="docs/gallery/adaptive/awesome-llm-apps-150k.svg"><img src="docs/gallery/adaptive/awesome-llm-apps-150k.svg" width="100%" alt="Awesome LLM Apps. AI Agents, Skills &amp; RAG Apps. 150K GitHub Stars."></a>
</h1>

<div align="center">

AI agents, skills, and RAG apps built with Gemini, OpenAI GPT, Claude, and open-source models.

**100% free and open source.** Clone&nbsp;it,&nbsp;ship&nbsp;it,&nbsp;sell&nbsp;it.

[🚀 Quick start](#-quick-start) · [📂 All templates](#-browse-all-templates) · [📖 Tutorials](https://www.theunwindai.com)

</div>

## Featured projects

<table>
  <tr>
    <td align="center" width="33%" valign="top">
      <a href="voice_ai_agents/excaliflow_live/"><img src="docs/gallery/adaptive/excaliflow.svg" alt="ExcaliFlow Live turns your voice into an editable diagram"></a><br>
      <a href="voice_ai_agents/excaliflow_live/"><sub><b>ExcaliFlow Live</b></sub></a>
    </td>
    <td align="center" width="33%" valign="top">
      <a href="voice_ai_agents/insurance_claim_live_agent_team/"><img src="docs/gallery/adaptive/insurance-claim-live-team.svg" alt="Collect a claim for an adjuster to review"></a><br>
      <a href="voice_ai_agents/insurance_claim_live_agent_team/"><sub><b>Insurance Claim Live Agent Team</b></sub></a>
    </td>
    <td align="center" width="33%" valign="top">
      <a href="plugins/open-capture/"><img src="docs/gallery/adaptive/open-capture.svg" alt="Record a UI change for a pull request"></a><br>
      <a href="plugins/open-capture/"><sub><b>Open Capture</b></sub></a>
    </td>
  </tr>
  <tr>
    <td align="center" width="33%" valign="top">
      <a href="agent_skills/self-improving-agent-skills/"><img src="docs/gallery/adaptive/self-improving-agent-skills.svg" alt="Compare a skill with a revised version"></a><br>
      <a href="agent_skills/self-improving-agent-skills/"><sub><b>Self-Improving Agent Skills</b></sub></a>
    </td>
    <td align="center" width="33%" valign="top">
      <a href="advanced_ai_agents/multi_agent_apps/agent_teams/ai_pr_review_agent_team/"><img src="docs/gallery/adaptive/openbot-pr-review-team.svg" alt="Test pull requests and flag those that need review"></a><br>
      <a href="advanced_ai_agents/multi_agent_apps/agent_teams/ai_pr_review_agent_team/"><sub><b>OpenBot Proactive AI Agent</b></sub></a>
    </td>
    <td align="center" width="33%" valign="top">
      <a href="always_on_agents/always_on_hn_briefing_agent/"><img src="docs/gallery/adaptive/always-on-hn-briefing.svg" alt="Rank stories for a morning digest"></a><br>
      <a href="always_on_agents/always_on_hn_briefing_agent/"><sub><b>Always-on HN Briefing Agent</b></sub></a>
    </td>
  </tr>
</table>

## 🚀 Quick start

Install the Project Graveyard skill in your coding agent:

```bash
npx skills add https://github.com/Shubhamsaboo/awesome-llm-apps/tree/main/agent_skills/project-graveyard
```

Then ask it: *"why do I never finish my side projects?"*

Or run the AI Travel Agent. You enter your OpenAI and SerpAPI keys in the app, and API usage may cost money.

```bash
git clone https://github.com/Shubhamsaboo/awesome-llm-apps.git
cd awesome-llm-apps/starter_ai_agents/ai_travel_agent
pip install -r requirements.txt
streamlit run travel_agent.py
```

> 📬 New templates every week. [Get them in your inbox from Unwind AI](https://www.theunwindai.com).

## 📂 Browse all templates

<div align="center">

[Agent Skills](#-agent-skills) · [Plugins](#-coding-agent-plugins) · [Standalone Apps](#-standalone-apps--tools) · [Starter Agents](#-starter-ai-agents)<br>
[Always-on](#-always-on-agents) · [Multi-agent Teams](#-multi-agent-teams) · [Voice](#-voice-ai-agents) · [Generative UI](#-generative-ui-and-agentic-frontends)<br>
[Game-Playing](#-autonomous-game-playing-agents) · [MCP](#-mcp-ai-agents) · [RAG](#-rag-retrieval-augmented-generation) · [Crash Courses](#-ai-agent-framework-crash-courses)

</div>

### 🧩 Agent Skills

*Install a skill with one command, then ask for it in plain English. [Browse all skills →](agent_skills/)*

*   [⚰️ Project Graveyard](agent_skills/project-graveyard/) - Finds abandoned side projects, why each died, and which to revive
*   [👁️ First Reader](agent_skills/first-reader/) - Simulates readers going through your draft and marks where they stop
*   [🔭 Scope Creep Detector](agent_skills/scope-creep-detector/) - Flags changes in a diff that go beyond its stated intent
*   [🏺 Commit Archaeologist](agent_skills/commit-archaeologist/) - Reconstructs why a piece of code exists from its git history
*   [🩺 Dependency Doctor](agent_skills/dependency-doctor/) - Checks a manifest for unpinned, obsolete, and conflicting packages
*   [🧠 Advisor Orchestrator Worker](agent_skills/advisor-orchestrator-worker/) - Runs parallel workers with a stronger model as advisor
*   [🎙️ Thinking Out Loud](agent_skills/thinking-out-loud/) - Turns a voice ramble into a brief you approve before the agent acts
*   [🧾 Notary](agent_skills/notary/) - Makes your agent show a checkable source for every number it reports
*   [📨 Shift Brief](agent_skills/shift-brief/) - Packs a task and its files so a teammate's agent can start on its own
*   [♾️ Self-Improving Agent Skills](agent_skills/self-improving-agent-skills/) - Tests and rewrites your skills with Gemini and Google ADK

### 🔌 Coding Agent Plugins

*Plugins for Antigravity, Claude Code, Codex, and Cursor that bundle skills, CLIs, and MCP servers.*

*   [🎬 Open Capture](plugins/open-capture/) - Records UI changes and edits them into demo videos for your pull request

### 🧰 Standalone Apps & Tools

*Web apps, browser extensions, and agent playbooks you can use as they are.*

*   [🎨 ExcaliFlow Live](voice_ai_agents/excaliflow_live/) - Draws an editable diagram while you talk, using Gemini Live
*   [🪡 Needle](advanced_llm_apps/needle/) - Searches webpages by meaning and highlights the best match, using TypeSafe Jev
*   [🌀 Ripple](advanced_llm_apps/ripple/) - Finds what else to change when you edit a Google Doc, using TypeSafe Jev
*   [📺 Take Back Your TV](advanced_llm_apps/take-back-your-tv/) - Replaces your smart TV's ad-filled home screen with your own photos

### 🌱 Starter AI Agents

*Begin with a CSV or a trip plan, then work up to earnings calls and public records.*

*   [❤️‍🩹 AI Breakup Recovery Agent](starter_ai_agents/ai_breakup_recovery_agent/) - Offers support, closure, and a daily recovery routine
*   [📊 AI Data Analysis Agent](starter_ai_agents/ai_data_analysis_agent/) - Answers plain-English questions about any CSV or Excel file
*   [🛫 AI Travel Agent](starter_ai_agents/ai_travel_agent/) - Plans day-by-day trips with OpenAI or a local model
*   [💸 AI x402 Paying Agent](starter_ai_agents/ai_x402_paying_agent/) - Pays for data per call from its own wallet, with no subscriptions
*   [🔄 Mixture of Agents](starter_ai_agents/mixture_of_agents/) - Asks several LLMs the same question and combines their answers
*   [💹 xAI Finance Agent](starter_ai_agents/xai_finance_agent/) - Analyzes stocks with Grok, market data, and web search
*   [🔍 OpenAI Research Agent](starter_ai_agents/openai_research_agent/) - Researches a topic with several agents and writes a cited report
*   [🛡️ AI Agent Governance](advanced_ai_agents/single_agent_apps/ai_agent_governance/) - Allows, blocks, or asks a human to approve each agent action
*   [🏚️ AI Home Renovation Agent](advanced_ai_agents/multi_agent_apps/ai_home_renovation_agent/) - Turns room photos into a plan and Nano Banana Pro renders
*   [🧠 DevPulse AI](advanced_ai_agents/multi_agent_apps/devpulse_ai/) - Scores signals from GitHub, arXiv, and Hacker News into one digest
*   [💼 AI VC Due Diligence Agent Team](advanced_ai_agents/multi_agent_apps/agent_teams/ai_vc_due_diligence_agent_team/) - Researches a startup and writes an investment analysis
*   [🤝 AI Consultant Agent](advanced_ai_agents/single_agent_apps/ai_consultant_agent/) - Researches a market on the web and recommends a strategy
*   [🏗️ AI System Architect Agent](advanced_ai_agents/single_agent_apps/ai_system_architect_r1/) - Reviews software architecture with DeepSeek R1 and Claude
*   [💰 AI Financial Coach Agent](advanced_ai_agents/multi_agent_apps/ai_financial_coach_agent/) - Analyzes your budget, debt, and savings, then builds a plan
*   [🎬 AI Movie Production Agent](advanced_ai_agents/single_agent_apps/ai_movie_production_agent/) - Drafts a script outline and suggests a cast from your idea
*   [📈 AI Investment Agent](advanced_ai_agents/single_agent_apps/ai_investment_agent/) - Compares stocks using Yahoo Finance data and company news
*   [📡 Earnings Call Analyst Agent](advanced_ai_agents/single_agent_apps/earnings_call_analyst_agent/) - Analyzes a YouTube earnings call in sync with playback
*   [🏋️‍♂️ AI Health & Fitness Agent](advanced_ai_agents/single_agent_apps/ai_health_fitness_agent/) - Builds diet and workout plans around your goals
*   [🚀 AI Product Launch Intelligence Agent](advanced_ai_agents/multi_agent_apps/product_launch_intelligence_agent/) - Studies how competitors launch their products
*   [🕵️ AI Fraud Investigation Agent](advanced_ai_agents/single_agent_apps/ai_fraud_investigation_agent/) - Flags childcare sites whose public records don't add up
*   [🗞️ AI Journalist Agent](advanced_ai_agents/single_agent_apps/ai_journalist_agent/) - Researches, writes, and edits articles on any topic
*   [💚 AI Mental Wellbeing Agent](advanced_ai_agents/multi_agent_apps/ai_mental_wellbeing_agent/) - Builds a mental health support plan with a team of agents
*   [📑 AI Meeting Agent](advanced_ai_agents/single_agent_apps/ai_meeting_agent/) - Prepares background, industry insights, and a strategy for a meeting
*   [🧬 AI Self-Evolving Agent](advanced_ai_agents/multi_agent_apps/ai_self_evolving_agent/) - Turns a goal into code with EvoAgentX, then checks and fixes it
*   [👨🏻‍💼 AI Sales Intelligence Agent Team](advanced_ai_agents/multi_agent_apps/agent_teams/ai_sales_intelligence_agent_team/) - Builds battle cards from live competitor research

### ⏰ Always-on Agents

*Background agents that run on a schedule and report what needs your attention.*

*   [📰 Always-on Hacker News Briefing Agent](always_on_agents/always_on_hn_briefing_agent/) - Sends a ranked daily brief to Slack or email
*   [📡 Release Radar Agent](always_on_agents/release_radar_agent/) - Alerts you to breaking, security, and major dependency releases

### 🤝 Multi-agent Teams

*Several agents split one job, each with its own role.*

*   [🟢 Antigravity SDK Agent Fleet](advanced_ai_agents/multi_agent_apps/agent_substrate_fleet/) - Shows how 100 agents share 20 workers and keep their files
*   [🧲 AI Competitor Intelligence Agent Team](advanced_ai_agents/multi_agent_apps/agent_teams/ai_competitor_intelligence_agent_team/) - Turns competitor websites into detailed reports
*   [🎨 AI Game Design Agent Team](advanced_ai_agents/multi_agent_apps/agent_teams/ai_game_design_agent_team/) - Develops a game concept with a team of design specialists
*   [👨‍⚖️ AI Legal Agent Team](advanced_ai_agents/multi_agent_apps/agent_teams/ai_legal_agent_team/) - Reviews contracts and plans legal strategy, cloud or local
*   [💼 AI Recruitment Agent Team](advanced_ai_agents/multi_agent_apps/agent_teams/ai_recruitment_agent_team/) - Screens resumes, drafts replies, and schedules interviews
*   [🏠 AI Real Estate Agent Team](advanced_ai_agents/multi_agent_apps/agent_teams/ai_real_estate_agent_team/) - Finds properties, analyzes the market, and suggests options
*   [💻 Multimodal Coding Agent Team](advanced_ai_agents/multi_agent_apps/agent_teams/multimodal_coding_agent_team/) - Solves a coding problem from a photo and runs the code
*   [🖌️ Multimodal UI/UX Feedback Agent Team](advanced_ai_agents/multi_agent_apps/agent_teams/multimodal_uiux_feedback_agent_team/) - Critiques a landing page and makes a new version
*   [🌏 AI Travel Planner Agent Team](advanced_ai_agents/multi_agent_apps/agent_teams/ai_travel_planner_agent_team/) - Plans flights, hotels, activities, and budget for a trip
*   [⚖️ LLM Panel Agent Team](advanced_ai_agents/multi_agent_apps/agent_teams/llm_panel_agent_team/) - Has three models review a diff separately, then debate it
*   [🔍 AI PR Review Agent Team](advanced_ai_agents/multi_agent_apps/agent_teams/ai_pr_review_agent_team/) - Clones and tests your repo's new PRs every week in OpenBot

### 🔊 Voice AI Agents

*Agents that listen, speak, and in some cases see through your camera.*

*   [🎧 AI Audio Tour Agent](voice_ai_agents/ai_audio_tour_agent/) - Creates spoken walking tours from your location and interests
*   [📞 Customer Support Voice Agent](voice_ai_agents/customer_support_voice_agent/) - Answers support questions aloud from your own docs
*   [🛡️ Insurance Claim Live Agent Team](voice_ai_agents/insurance_claim_live_agent_team/) - Takes claims by voice and inspects damage on camera

### 🪟 Generative UI and Agentic Frontends

*Agents that build the interface as they work: dashboards, graphs, components, and MCP apps.*

*   [🛠️ AI MCP App Builder](generative_ui_agents/ai-mcp-app-builder/) - Builds an MCP app from a description and runs it in a sandbox
*   [🧠 AI Knowledge Explorer](generative_ui_agents/ai-knowledge-explorer/) - Turns documents or code into a knowledge graph you can explore
*   [🎮 AI Negotiation Battle Simulator](advanced_ai_agents/multi_agent_apps/ai_negotiation_battle_simulator/) - Shows two agents haggling over a used car live
*   [🎛️ AI Shadcn Component Generator](generative_ui_agents/ai-shadcn-component-generator/) - Builds shadcn/ui components from a plain-English prompt
*   [📊 AI Dashboard Canvas Agent](generative_ui_agents/ai-dashboard-canvas-agent/) - Adds live charts and metrics to a dashboard as you chat
*   [✈️ MCP Apps Generative UI Showcase](generative_ui_agents/mcp-apps-generative-ui-showcase/) - Books simulated trips and runs a kanban board in chat
*   [🔍 AI Deep Research Agent](generative_ui_agents/ai-deep-research-agent/) - Shows each research step as a live card in a workspace
*   [🪙 AI Financial Coach Agent](generative_ui_agents/ai-financial-coach-agent/) - Shows budget, savings, and debt plans as interactive cards
*   [🗂️ Generative UI Starter Project](generative_ui_agents/generative-ui-starter-project/) - Gives you and the agent a kanban board to edit together

### 🎮 Autonomous Game-Playing Agents

*Two agents, one board, and rules that check every move.*

*   [♟️ AI Chess Agent](advanced_ai_agents/autonomous_game_playing_agent_apps/ai_chess_agent/) - Pits two agents against each other, with every move validated
*   [🎲 AI Tic-Tac-Toe Agent](advanced_ai_agents/autonomous_game_playing_agent_apps/ai_tic_tac_toe_agent/) - Pits two different LLMs against each other, move by move

### 🔗 MCP AI Agents

*Agents that reach tools, APIs, and data through the Model Context Protocol (MCP).*

*   [📦 Dependency Upgrade Advisor](mcp_ai_agents/dependency_upgrade_advisor/) - Finds breaking changes before you upgrade a package
*   [🔀 Multi-MCP Agent Router](mcp_ai_agents/multi_mcp_agent_router/) - Routes each request to a specialist with its own MCP tools
*   [🔌 OpenAI Remote MCP Tool Bridge](mcp_ai_agents/openai_remote_mcp_bridge/) - Connects OpenAI function calling to remote MCP servers
*   [🌐 Browser MCP Agent](mcp_ai_agents/browser_mcp_agent/) - Controls a real browser with plain-English commands

### 📚 RAG (Retrieval Augmented Generation)

*Answer questions from your own documents, from a basic chain to agents that check their sources.*

*   [🧬 Multimodal Agentic RAG](rag_tutorials/multimodal_agentic_rag/) - Searches text, PDFs, images, audio, and video with citations
*   [🎬 Multimodal Video Moment Finder](advanced_llm_apps/multimodal_video_moment_finder/) - Finds a video moment from a description or screenshot
*   [🕸️ Knowledge Graph RAG with Citations](rag_tutorials/knowledge_graph_rag_citations/) - Follows links across documents and cites sources
*   [📎 Typed Agentic RAG with Pydantic AI](rag_tutorials/agentic_typed_rag_pydanticai/) - Validates every citation or refuses to answer
*   [🧾 Financial Claim Verifier](rag_tutorials/financial_claim_verifier/) - Catches wrong numbers in AI answers about financial filings
*   [🔄 Corrective RAG (CRAG)](rag_tutorials/corrective_rag/) - Grades retrieved documents and corrects weak results
*   [🖼️ Vision RAG](rag_tutorials/vision_rag/) - Answers questions about charts, images, and PDF pages
*   [📠 RAG with Database Routing](rag_tutorials/rag_database_routing/) - Sends each question to the right database
*   [🖥️ Local Hybrid Search RAG](rag_tutorials/local_hybrid_search_rag/) - Combines keyword search, vector search, and reranking locally
*   [🔥 Agentic RAG with Embedding Gemma](rag_tutorials/agentic_rag_embedding_gemma/) - Runs embeddings and generation locally with Ollama
*   [🐋 Qwen 3 Local RAG Reasoning Agent](rag_tutorials/qwen_local_rag/) - Chats with documents using Qwen, Gemma, or DeepSeek
*   [🤔 Gemini Agentic RAG](rag_tutorials/gemini_agentic_rag/) - Rewrites queries and searches the web when documents fall short
*   [⛓️ Basic RAG Chain](rag_tutorials/rag_chain/) - Answers questions about research papers with a LangChain pipeline

### 🎓 AI Agent Framework Crash Courses

*Hands-on Python lessons that go from your first agent to multi-agent systems.*

*   [🔵 Google ADK Crash Course](ai_agent_framework_crash_course/google_adk_crash_course/) - Covers tools, memory, callbacks, and agent teams in 9 modules
*   [🟢 OpenAI Agents SDK Crash Course](ai_agent_framework_crash_course/openai_sdk_crash_course/) - Covers guardrails, handoffs, and voice in 11 modules

---

<div align="center">

⭐ **[Star the repo](https://github.com/Shubhamsaboo/awesome-llm-apps/stargazers)** to help others find it.

<sub>
<!-- Keep these links. Translations will automatically update with the README. -->
<a href="https://www.readme-i18n.com/Shubhamsaboo/awesome-llm-apps?lang=de">Deutsch</a> ·
<a href="https://www.readme-i18n.com/Shubhamsaboo/awesome-llm-apps?lang=es">Español</a> ·
<a href="https://www.readme-i18n.com/Shubhamsaboo/awesome-llm-apps?lang=fr">français</a> ·
<a href="https://www.readme-i18n.com/Shubhamsaboo/awesome-llm-apps?lang=ja">日本語</a> ·
<a href="https://www.readme-i18n.com/Shubhamsaboo/awesome-llm-apps?lang=ko">한국어</a> ·
<a href="https://www.readme-i18n.com/Shubhamsaboo/awesome-llm-apps?lang=pt">Português</a> ·
<a href="https://www.readme-i18n.com/Shubhamsaboo/awesome-llm-apps?lang=ru">Русский</a> ·
<a href="https://www.readme-i18n.com/Shubhamsaboo/awesome-llm-apps?lang=zh">中文</a>
</sub>

<sub>Released under the <a href="LICENSE">Apache-2.0 license</a>.</sub>

</div>
