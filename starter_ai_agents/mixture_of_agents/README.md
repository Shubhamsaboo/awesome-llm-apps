# Mixture of Agents

Ask one question, compare four independent answers and watch an aggregator combine them. If one model fails, the app uses the remaining answers. If all fail, it skips aggregation.

## Run locally

Use Python 3.11. The default **Panel** mode requires a [Together API key](https://api.together.ai/settings/api-keys). The default setup sends your question to four hosted models and makes one more request to combine their replies. API usage may cost money.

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

Install pytest and run `python -m pytest -v` in this folder. Tests replace provider calls with local responses and require no credentials.

## Compare with single-model routing

The default **Panel** asks several models and combines their answers. To try one model per turn, run **pip install -r requirements-router.txt** and set OPENAI_API_KEY and TOGETHERAI_API_KEY in your local environment. Choose **Route one model** in the sidebar. RouteLLM uses its matrix factorization router to choose between ROUTER_STRONG_MODEL (default gpt-4o-mini) and the first Together reference model. The first request may download router weights. The selected model appears below each answer. Only the conversation text and roles go into the next request.

## Critique and revise

Choose **Critique and revise** to use GPT-OSS on Groq without a Together key. Enter a Groq key in the sidebar or set `GROQ_API_KEY`. The app asks for three drafts in parallel, combines successful drafts and runs one to three rounds of critique and revision. Expand the history to compare the original with each revision. A typical two-round run makes eight model calls before retries.
