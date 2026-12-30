# 🎧 Self-Guided AI Audio Tour Agent

Generate a spoken walking audio tour for any location, tailored to your interests, tour duration, and narrator style — powered end-to-end by the **Google Gemini API**.

## How It Works

The app has two files so it is easy to read and customize:

- [`tour_agent.py`](tour_agent.py) — Runs the 3-step Gemini pipeline:
  1. **Parallel grounded research (`gemini-helium` + Google Search):** Researches only the interests you selected (Architecture, History, Culture, Culinary) concurrently.
  2. **Script assembly (`gemini-helium`):** Weaves the researched notes into a single natural, spoken walking tour with smooth transitions in your chosen guide style.
  3. **Speech synthesis (`gemini-3.8-flash-tts`):** Converts the script into a downloadable `.wav` audio tour using Gemini TTS (`v1beta` `speech_config`), automatically splitting longer tours into clean chunks.
- [`ai_audio_tour_agent.py`](ai_audio_tour_agent.py) — Minimal Streamlit UI for choosing your location, interests, duration (5–60 min), narrator voice, and guide style.

## Models & Environment Overrides

| Variable | Default | Purpose |
| --- | --- | --- |
| `GEMINI_API_KEY` | *(entered in sidebar)* | Optional fallback key (a key entered in the sidebar overrides it for that session) |
| `GEMINI_MODEL` | `gemini-helium` | Model used for Google Search-grounded research and script assembly |
| `GEMINI_TTS_MODEL` | `gemini-3.8-flash-tts` | Gemini TTS model used to narrate the tour |
| `GEMINI_TTS_VOICE` | `Kore` | Default prebuilt Gemini voice (`Kore`, `Aoede`, `Charon`, `Puck`, `Fenrir`, `Leda`) |

## Quick Start

1. Move into the app folder and install the dependencies:

```bash
cd awesome-llm-apps/voice_ai_agents/ai_audio_tour_agent
pip install -r requirements.txt
```

2. Get a Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey).

3. Launch the app:

```bash
streamlit run ai_audio_tour_agent.py
```

4. Enter your Gemini API key in the sidebar (or export `GEMINI_API_KEY`), pick a location, interests, duration, and guide style, and click **Generate Tour**.

You can replay or download the tour in the same session while editing your next destination. The script and WAV filename keep the original location until you click **Generate Tour** again.

If Gemini returns no text, the app tells you which research topic came back empty or whether the final script was empty. Click **Generate Tour** to start a new attempt. If narration fails, you can still read the new script.

## Offline Tests

Run the unit tests without making live API calls:

```bash
python -m unittest -v test_audio_tour_agent
```
