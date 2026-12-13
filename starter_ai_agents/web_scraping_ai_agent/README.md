# 🕷️ Web Scraping AI Agent

### 🎓 FREE Step-by-Step Tutorial 
**👉 [Click here to follow our complete step-by-step tutorial](https://www.theunwindai.com/p/build-a-web-scraping-ai-agent-with-llama-3-2-running-locally) and learn how to build this from scratch with detailed code walkthroughs, explanations, and best practices.**

Use **ScrapeGraphAI** to extract structured data from a website with a natural language prompt. Both Streamlit apps fetch the website from your machine. Choose where the model runs:

| App | Model | What you need |
| --- | --- | --- |
| `local_ai_scrapper.py` | Ollama on your machine | Ollama and the two models below |
| `ai_scrapper.py` | OpenAI's API | An OpenAI API key. The app sends the prompt and page content to the hosted model. |

---

## 🚀 Getting Started

1. **Clone the repository**
```bash
git clone https://github.com/Shubhamsaboo/awesome-llm-apps.git
cd awesome-llm-apps/starter_ai_agents/web_scraping_ai_agent
```

2. **Install the app and browser dependencies** in a Python virtual environment:

```bash
python -m pip install -r requirements.txt
python -m playwright install chromium
```

3. **Start one of the two apps.**

**Local Ollama models.** Install [Ollama](https://ollama.com/download) and start it on `localhost:11434` (with `ollama serve` if it is not already running). Download the chat and embedding models, then launch the local app:

```bash
ollama pull llama3.2
ollama pull nomic-embed-text
python -m streamlit run local_ai_scrapper.py
```

**OpenAI-hosted models.** Start the hosted-model app and enter your OpenAI API key in its password field:

```bash
python -m streamlit run ai_scrapper.py
```

The model picker offers GPT-6.2 Sol by default and GPT-4o as an alternative. GPT-6.2 Sol replaces GPT-5 after its shutdown on December 11, 2026. To change the first choice, set `OPENAI_MODEL` before starting the app:

```bash
export OPENAI_MODEL="gpt-6.2-sol"
```

---

## 💡 Use Cases

### E-commerce Scraping
```python
# Extract product information
prompt = "Extract product names, prices, and availability"
```

### Content Aggregation
```python
# Convert articles to structured data
prompt = "Extract article title, author, date, and main content"
```

### Competitive Intelligence
```python
# Monitor competitor websites
prompt = "Extract pricing, features, and updates"
```

### Lead Generation
```python
# Extract contact information
prompt = "Find company names, emails, and phone numbers"
```

---

## 🔧 How It Works

1. Enter the website URL and describe the information you want.
2. Select **Scrape**. ScrapeGraphAI fetches the page and uses the selected app's model to extract the requested information.
3. Read the result in the Streamlit app.

---

## 🧪 Tests

The offline tests run a real ScrapeGraphAI graph on a local HTML page against a fake OpenAI endpoint and check the model id and the request. They need no API key or network:

```bash
pip install -r requirements.txt pytest
pytest -v test_openai_model.py
```

---

## 📖 Documentation

- **ScrapeGraphAI Library**: [ScrapeGraphAI GitHub](https://github.com/ScrapeGraphAI/Scrapegraph-ai)

---
