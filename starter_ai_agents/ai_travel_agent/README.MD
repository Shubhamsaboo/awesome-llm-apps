# 🛫 AI Travel Agent

Enter a destination and dates. One agent researches the trip on the web, a second turns the notes into a day-by-day plan, and you can download the result as a calendar file.

## Run it

You need Python 3.11 or newer and an [OpenAI API key](https://platform.openai.com/api-keys). Model and web search usage is billed to your OpenAI account.

```bash
git clone https://github.com/Shubhamsaboo/awesome-llm-apps.git
cd awesome-llm-apps/starter_ai_agents/ai_travel_agent
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run travel_agent.py
```

Enter your key in the sidebar, or copy `.env.example` to `.env` and set it there.

### Run the model locally

Install [Ollama](https://ollama.com/download), then download the default model (about 7 GB):

```bash
ollama pull qwen3.5
```

Choose **Ollama (local)** in the sidebar. No API key is needed. The model runs on your machine and reads travel guides from [Wikivoyage](https://en.wikivoyage.org/).

## How it works

1. **Researcher** searches the web (OpenAI) or Wikivoyage (Ollama) and returns short notes with links.
2. **Planner** has no tools. It turns the notes into an `Itinerary`, a Pydantic model with one entry per day.
3. Plain Python checks the number of days, adds the dates and writes the `.ics` file. Each trip gets its own calendar event IDs, even when two trips start on the same date. Downloading the same plan again keeps those IDs.

Read [`itinerary.py`](itinerary.py) for the agents and calendar, then [`travel_agent.py`](travel_agent.py) for the Streamlit page. Check opening hours and prices before you book.

## Settings

| Variable | Default | Purpose |
| --- | --- | --- |
| `OPENAI_API_KEY` | none | Used when the sidebar field is empty |
| `OPENAI_MODEL` | `gpt-6-luna` | Any Responses API model with web search and structured outputs |
| `OLLAMA_MODEL` | `qwen3.5` | Any Ollama model that supports tools |

## Test it

The tests mock every model call, so they need no key:

```bash
pip install pytest
python -m pytest -v
```
