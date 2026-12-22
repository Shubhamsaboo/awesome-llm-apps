# 🛡️ Life Insurance Coverage Advisor Agent

A Streamlit application that helps users estimate the amount of term life insurance they may need and surfaces currently available policy options. The app is powered by the **Agno** agent framework, uses **OpenAI GPT-6.1 Terra** (`gpt-6.1-terra`) as the LLM, the **E2B** sandbox for deterministic coverage calculations, and **Firecrawl** for live web research.

## Highlights
- Minimal intake form (age, income, dependents, debt, assets, existing cover, horizon, location).
- The agent runs Python code inside an E2B sandbox to calculate coverage with a discounted cash-flow style income replacement model.
- Firecrawl search is used to gather the latest term-life products for the user’s geography and coverage needs.
- Returns a concise coverage estimate, calculation breakdown, and up to three product suggestions with source links.

## Prerequisites
You will need API keys for each external service:

| Service | Purpose | Where to get it |
| --- | --- | --- |
| OpenAI (`gpt-6.1-terra`) | Core reasoning model | https://platform.openai.com/api-keys |
| Firecrawl | Web search + crawl tooling | https://www.firecrawl.dev/app/api-keys |
| E2B | Secure code execution sandbox | https://e2b.dev |

## Installation
1. Clone the GitHub repository

```bash
git clone https://github.com/Shubhamsaboo/awesome-llm-apps.git
cd awesome-llm-apps/starter_ai_agents/ai_life_insurance_advisor_agent
```
2. Create and activate a virtual environment (optional but recommended).

3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
4. Optional: choose a different OpenAI model. The default is `gpt-6.1-terra`, the replacement OpenAI recommends for `gpt-5-mini`, which shuts down on Dec 11, 2026. The agent uses OpenAI's Responses API because `gpt-6.1-terra` only calls tools there.
   ```bash
   export OPENAI_MODEL="gpt-6.1-terra"
   ```
5. Run the Streamlit app:
   ```bash
   streamlit run life_insurance_advisor_agent.py
   ```

## Using the App
1. Enter your OpenAI, Firecrawl, and E2B API keys in the sidebar (keys are kept in the local Streamlit session).
2. Provide the requested financial information and choose an income replacement horizon.
3. Click **Generate Coverage & Options** to launch the Agno agent workflow.
4. Review the recommended coverage, rationale, and suggested insurers. Raw agent output is available in an expander for debugging.

## Tests
The offline tests cover the numeric helpers and run the agent against a fake OpenAI endpoint and a fake E2B sandbox, checking the model id, the endpoint and the tools on every request. They need no API key or network:

```bash
pip install -r requirements.txt pytest
pytest -v
```

## Disclaimer
This project is for educational and prototyping purposes only and does **not** provide licensed financial advice. Always validate the output with a qualified professional and confirm details directly with insurance providers.
