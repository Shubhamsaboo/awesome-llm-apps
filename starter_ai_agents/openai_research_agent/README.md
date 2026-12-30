# OpenAI Researcher Agent
A multi-agent research application built with OpenAI's Agents SDK and Streamlit. This application enables users to conduct comprehensive research on any topic by leveraging multiple specialized AI agents.

### Features

- Multi-Agent Architecture:
    - Triage Agent: Plans the research approach and coordinates the workflow
    - Research Agent: Searches the web and gathers relevant information
    - Editor Agent: Compiles collected facts into a comprehensive report

- Automatic Fact Collection: Captures important facts from research with source attribution
- Structured Report Generation: Creates well-organized reports with titles, outlines, and source citations
- Interactive UI: Built with Streamlit for easy research topic input and results viewing
- Tracing and Monitoring: Integrated tracing for the entire research workflow

### How to get Started?

1. Clone the GitHub repository
```bash
git clone https://github.com/Shubhamsaboo/awesome-llm-apps.git
cd awesome-llm-apps/starter_ai_agents/openai_research_agent
```

2. Install the required dependencies:

```bash
pip install -r requirements.txt
```

3. Copy `.env.example` to `.env` and set `OPENAI_API_KEY` from your [OpenAI API account](https://platform.openai.com/). Keep `.env` out of version control.

   Optionally set `OPENAI_MODEL` to another Responses API model that supports web search, function calling and structured outputs. All three agents default to `gpt-6-luna` when the setting is unset or blank.

4. Run the team of AI Agents
```bash
streamlit run research_agent.py
```

Then open your browser and navigate to the URL shown in the terminal (typically http://localhost:8501).

### Research Process:
- Enter a research topic in the sidebar or select one of the provided examples
- Click "Start Research" to begin the process
- View the research process in real-time on the "Research Process" tab
- Once complete, switch to the "Report" tab to view and download the generated report
### Offline tests

Run `python -m unittest -v test_model_config` from this directory. The tests start the Streamlit app without making API calls.
