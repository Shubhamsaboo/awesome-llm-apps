# 🎙️ AI Speech Trainer Agent

Upload a short rehearsal and get a transcript, delivery measurements and specific changes to try on your next take.

Streamlit sends the MP4 to a local FastAPI server. MoviePy extracts the audio, faster-whisper transcribes it, Librosa measures pace and vocal variation, and OpenCV samples face visibility. Two Agno agents use Together to review the transcript and turn the measurements into feedback. The app calculates the score from the validated rubric.

## Run locally

Use Python 3.11. From the repository root, run the following commands.

```bash
cd advanced_ai_agents/multi_agent_apps/ai_speech_trainer_agent
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Create a local `.env` in this project directory. Keep it out of version control.

```dotenv
TOGETHER_API_KEY=your_key_here
```

| Setting | Purpose |
| --- | --- |
| `TOGETHER_MODEL` | Optional Together chat model ID for both reviewers. Defaults to the Agno Together adapter's model. Choose a model available to your account that supports JSON responses. |
| `WHISPER_MODEL` | Local Whisper model name or directory. Defaults to `small`. The first run may download weights. |
| `SPEECH_EXPRESSIONS` | Set to `1` only after installing the optional expression dependencies below. |

Start the API from the project directory.

```bash
cd backend
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

In another terminal, start in the same project directory.

```bash
source .venv/bin/activate
cd frontend
python -m streamlit run Home.py
```

1. Upload an MP4 with an audio track. Start with a 15 to 30 second clip. The limits are two minutes and 100 MiB.
2. Select **Analyze video** to see the transcript, words per minute and face visibility.
3. Select **View feedback** to see the rubric, performance chart and rehearsal suggestions.

Video frames and audio stay on the local server. The transcript, measurements and content review go to Together. Provider usage may incur charges. Use recordings you have permission to process. The API clears its temporary files after each request.

## Reading the feedback

Each scored category contributes one to five points. If the camera does not capture a detectable face, the report skips visual delivery and uses a maximum of 20 points instead of 25. Face visibility measures framing. It cannot establish eye contact or audience reaction.

For optional expression estimates, run `python -m pip install -r requirements-expressions.txt` from the project directory, set `SPEECH_EXPRESSIONS=1` and restart the API. This installs DeepFace and TensorFlow. First use may download additional weights. The timeline contains model estimates.

## API and offline tests

`POST /analyze` accepts a multipart file named `video`. Clients using the old `video_url` path field must send the recording itself. Read the four analysis fields as nested JSON objects. Strengths, weaknesses and suggestions are under `feedback_response`.

```bash
curl -F 'video=@rehearsal.mp4' http://127.0.0.1:8000/analyze
```

From the project directory, run the offline suite.

```bash
python -m pip install pytest httpx
cd backend
python -m pytest -q
```

The tests generate a short MP4, run the Streamlit upload and feedback pages against FastAPI, and exercise real video decoding and voice measurements. Whisper inference, Together responses and optional expression labels use test doubles. No keys or model downloads are required.

## Original project

Built by [@aminajavaid30](https://github.com/aminajavaid30) for the Global Agent Hackathon in May 2025. The [original demo](https://youtu.be/Sb0JPUpJTGQ), [architecture](visuals/ai_speech_trainer.drawio.png), [home screen](visuals/home.png) and [feedback screen](visuals/feedback.png) show the hackathon version.
