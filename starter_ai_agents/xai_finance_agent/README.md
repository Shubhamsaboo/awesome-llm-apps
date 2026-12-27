## 📊 AI Finance Agent with xAI Grok

A financial analysis agent powered by xAI's `grok-4.7` model (via Agno AgentOS), combining live stock data from YFinance with DuckDuckGo web search.

### Features

- Uses `grok-4.7` by default (override with `XAI_MODEL`)
- Real-time stock prices, fundamentals, and analyst data via YFinance
- Web search via DuckDuckGo (`ddgs`)
- Markdown tables for numerical data and concise bullet points for summaries

### Quick Start

1. Clone the repository and move into the app folder:

```bash
git clone https://github.com/Shubhamsaboo/awesome-llm-apps.git
cd awesome-llm-apps/starter_ai_agents/xai_finance_agent
```

2. Install the dependencies:

```bash
pip install -r requirements.txt
```

3. Set your xAI API key from the [xAI Console](https://console.x.ai/):

```bash
export XAI_API_KEY='your-api-key-here'
# Optional: override the default model (grok-4.7)
# export XAI_MODEL='grok-4.7'
```

4. Start AgentOS:

```bash
python xai_finance_agent.py
```

5. Visit [http://localhost:7777/health](http://localhost:7777/health) to confirm AgentOS is running (`"status": "ok"`), then connect it to the [AgentOS Control Plane](https://docs.agno.com/agent-os/connect-your-os).

### Offline Tests

```bash
pip install pytest
python -m pytest -v
```
