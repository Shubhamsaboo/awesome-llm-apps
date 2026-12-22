# Mixture of Agents

Ask one question, compare four independent answers and watch an aggregator combine them. If one model fails, the app uses the remaining answers. If all fail, it skips aggregation.

## Run locally

Use Python 3.11 and a [Together API key](https://api.together.ai/settings/api-keys). The default setup sends your question to four hosted models and makes one more request to combine their replies. API usage may cost money.

```bash
git clone https://github.com/Shubhamsaboo/awesome-llm-apps.git
cd awesome-llm-apps/starter_ai_agents/mixture_of_agents
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run mixture-of-agents.py
```

On Windows PowerShell, activate with `.venv\Scripts\Activate.ps1` instead of `source`.

Enter the API key in the app. Try “Compare SQLite and PostgreSQL for a small web app in three rows.” Select **Get Answer** and expand the individual responses to see what the combined answer kept.

## Choose models

The sidebar lists the active reference models and aggregator. To change them, set these optional variables before starting Streamlit. Choose chat model IDs from [Together's serverless catalog](https://docs.together.ai/docs/serverless/models).

```bash
export TOGETHER_REFERENCE_MODELS="Qwen/Qwen3.5-9B,zai-org/GLM-5.3-Flash"
export TOGETHER_AGGREGATOR_MODEL="deepseek-ai/DeepSeek-V4.1-Flash"
```

## Offline tests

Run `python -m unittest discover -v` in this folder. Tests replace provider calls with local responses and require no credentials.
