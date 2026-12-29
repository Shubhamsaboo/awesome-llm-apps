# AI Subtitle Pacing Agent

A line that fits on screen can still be too fast to read. This example gives a chat model a character budget for each subtitle, checks its edits in Python and sends back only the lines that failed. The model never writes the timecodes.

## Try the offline demo

Use Python 3.11+ and [uv](https://docs.astral.sh/uv/). The demo uses two scripted replies and needs no API key.

```bash
git clone https://github.com/Shubhamsaboo/awesome-llm-apps.git
cd awesome-llm-apps/starter_ai_agents/subtitle_pacing_agent
uv sync --frozen
uv run python app.py --demo
```

In [sample.srt](sample.srt), cue 3 lasts 1.5 seconds. At 17 characters per second it has room for 25 characters. The first suggestion fits, but it changes the departure time.

| Cue 3 | Characters | Decision |
| --- | ---: | --- |
| There are only 5 minutes left until departure! | 46 | Ask for a shorter line |
| Only 6 minutes! | 15 | Reject the changed number |
| Only 5 minutes left! | 20 | Accept for review |

## Check your own clip

```bash
uv run python app.py sample.srt --cps 15
```

This prints the length and budget of each fast cue. It runs locally even when a key is set. Choose a reading speed for your audience. The default of 17 is an example. The counter uses Unicode code points, counts spaces and treats a line break as one space.

## Suggest edits with a model

Copy `.env.example` to `.env` and set `SUBTITLE_API_KEY`. The defaults use [PopNow Chat Completions](https://popnow.ai/docs/chat). To switch services, set `SUBTITLE_BASE_URL` to the HTTPS API root, `SUBTITLE_MODEL` to a model that supports JSON object output and `SUBTITLE_API_KEY` to that service's key.

```bash
uv run --env-file .env python app.py sample.srt --suggest draft.srt
```

Only `--suggest` sends data to the configured provider and may incur charges. It sends fast cues with their IDs, text, budgets and any retry feedback. Use subtitles you have permission to share. Each run allows up to 12 fast cues totaling 3,000 characters, two requests and 1,024 output tokens per request. HTTP requests have a 30-second timeout.

[The checker](captions.py) accepts one plain line per cue and compares the numeric tokens in order. If an edit still fails after a second try, the draft keeps the original. Cues with no room for a single character stay unchanged. The program refuses to overwrite a file. Review the draft against the video for meaning, names and speaker changes.

The parser accepts plain UTF-8 SubRip files with unique numeric IDs, comma-separated milliseconds and blank lines between cues. It rejects styled text. Output uses the original cue IDs and timecodes, with blank lines between cues.

## Run the tests

```bash
uv run python -m unittest -v
```

The tests use fake model replies and mocked HTTP. They cover time budgets, malformed files, changes to numbers, selective retries, network errors and keeping the source intact.
