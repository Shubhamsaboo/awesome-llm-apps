### AI Email GTM Outreach Agent

### 🎓 FREE Step-by-Step Tutorial 
**👉 [Click here to follow our complete step-by-step tutorial](https://www.theunwindai.com/p/build-an-ai-email-gtm-outreach-agent-team) and learn how to build this from scratch with detailed code walkthroughs, explanations, and best practices.**

An end-to-end, multi-agent Streamlit app that automates B2B outreach using OpenAI GPT-6.2 Sol and Exa. It discovers relevant companies, finds the right contacts (Founder's Office, GTM/Sales leadership, Partnerships/BD, Product Marketing), researches website + Reddit insights, and drafts tailored emails in your selected style.

## Features

- **Multi-agent workflow**:
  - **Company Finder**: Uses Exa to discover companies matching your targeting and offering.
  - **Contact Finder**: Finds 2–3 relevant decision makers per company and emails (marks inferred emails clearly if needed).
  - **Researcher**: Pulls 2–4 interesting insights per company from their website and Reddit to enable genuine personalization.
  - **Email Writer**: Uses GPT-6.2 Sol to produce concise, structured outreach emails.

- **Operator controls**:
  - **Number of companies** to target (1–10)
  - **Email style**: Professional, Casual, Cold, or Consultative
  - Live stage-by-stage progress UI and results with clean section dividers

- **Security-first**:
  - API keys entered in the Streamlit sidebar; not hardcoded or committed

## Requirements

Install dependencies from `requirements.txt`:

```bash
pip install -r advanced_ai_agents/multi_agent_apps/ai_email_gtm_outreach_agent/requirements.txt
```

Required environment variables (set via sidebar or your shell):

- `OPENAI_API_KEY`
- `EXA_API_KEY`

Optional:

- `OPENAI_MODEL`: the model for all four agents. Defaults to `gpt-6.2-sol`.

## How to Run

```bash
streamlit run advanced_ai_agents/multi_agent_apps/ai_email_gtm_outreach_agent/ai_email_gtm_outreach_agent.py
```

## Usage

1. Enter your `OPENAI_API_KEY` and `EXA_API_KEY` in the left sidebar.
2. Provide targeting description and offering.
3. Choose number of companies and an email style.
4. Click “Start Outreach”. Watch the stages: Companies → Contacts → Research → Emails.
5. Review companies, contacts, research insights, and download or copy suggested emails.

## Notes

- The app uses `gpt-6.2-sol` through OpenAI's Responses API, which that model needs for tool calling. Set `OPENAI_MODEL` to use a different model. `gpt-5` shuts down on Dec 11, 2026, so do not set it back.
- Exa is used for web discovery; ensure your `EXA_API_KEY` is valid.

## Tests

The offline tests check the model id, the endpoint and the tools on every request, with no API key or network:

```bash
cd advanced_ai_agents/multi_agent_apps/ai_email_gtm_outreach_agent
pip install -r requirements.txt pytest
pytest -v
```

## Troubleshooting

- If the app stalls on a stage, verify your API keys and network connectivity.
- If JSON parsing errors occur, rerun the stage; models occasionally add extra text around JSON.
- For rate limits, reduce number of companies.

## Try another draft

Select **Reuse the last search** to change the email style or sender without repeating discovery. Only the last successful search in this session is available. Change the audience, offer, count or model, or clear the checkbox, to refresh it. Review the draft and verify contacts before sending.
