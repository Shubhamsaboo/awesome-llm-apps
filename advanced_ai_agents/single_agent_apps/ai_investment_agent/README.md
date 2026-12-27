## 📈 AI Investment Agent

### 🎓 FREE Step-by-Step Tutorial
**👉 [Click here to follow our complete step-by-step tutorial](https://www.theunwindai.com/p/build-ai-investment-agent-with-gpt-4o) to learn how this investment agent is structured.**

An investment analyst agent built with Agno's AgentOS framework, OpenAI's `gpt-6-luna` via the Responses API (override with `OPENAI_MODEL`), and Yahoo Finance tools.

### Features

- Compare performance, price trends, and fundamentals across stocks
- Pull company info, news, and analyst recommendations via YFinance
- Uses `gpt-6-luna` on the OpenAI Responses API by default (configurable via `OPENAI_MODEL`)
- Served via Agno AgentOS

### Quick Start

1. Clone the repository and move into the app folder:

```bash
git clone https://github.com/Shubhamsaboo/awesome-llm-apps.git
cd awesome-llm-apps/advanced_ai_agents/single_agent_apps/ai_investment_agent
```

2. Install the dependencies:

```bash
pip install -r requirements.txt
```

3. Set your OpenAI API key:

```bash
export OPENAI_API_KEY="your-api-key-here"
# Optional: override the default model (gpt-6-luna)
# export OPENAI_MODEL="gpt-6-luna"
```

4. Start AgentOS:

```bash
python investment_agent.py
```

5. Visit [http://localhost:7777/health](http://localhost:7777/health) to verify `"status": "ok"`, then connect to the [AgentOS Control Plane](https://docs.agno.com/agent-os/connect-your-os).

### Offline Tests

```bash
pip install pytest
python -m pytest -v
```
