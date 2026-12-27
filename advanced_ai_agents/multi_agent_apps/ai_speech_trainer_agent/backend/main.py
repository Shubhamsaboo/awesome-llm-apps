"""Local API for short speech recordings."""

import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, UploadFile

from agents.coordinator_agent import InvalidRecording, Report, analyze_recording

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
app = FastAPI(title="AI Speech Trainer")
MAX_UPLOAD = 100 * 1024 * 1024


@app.get("/")
def root():
    return {"message": "Welcome to the video analysis API!"}


@app.post("/analyze")
def analyze(video: UploadFile) -> Report:
    if not (video.filename or "").lower().endswith(".mp4"):
        raise HTTPException(415, "Upload an MP4 recording.")
    if not video.size:
        raise HTTPException(422, "The recording is empty.")
    if video.size > MAX_UPLOAD:
        raise HTTPException(413, "Choose a recording smaller than 100 MB.")
    if not os.getenv("TOGETHER_API_KEY", "").strip():
        raise HTTPException(503, "Set TOGETHER_API_KEY in the project .env and restart the API.")

    with TemporaryDirectory() as directory:
        path = Path(directory) / "speech.mp4"
        with path.open("wb") as target:
            shutil.copyfileobj(video.file, target)
        try:
            return analyze_recording(str(path))
        except InvalidRecording as exc:
            raise HTTPException(422, str(exc)) from exc
        except Exception as exc:
            # Provider errors can contain private transcripts and request details.
            raise HTTPException(
                502, "Analysis failed. Check the speech model, Together key and model settings."
            ) from exc
