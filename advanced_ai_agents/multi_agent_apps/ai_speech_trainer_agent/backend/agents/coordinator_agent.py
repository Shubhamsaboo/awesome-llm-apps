"""Run each stage once and pass validated results to the next stage."""

import os

from agno.models.together import Together
from pydantic import BaseModel

from agents.content_analysis_agent import ContentReview, review_content
from agents.facial_expression_agent import VisualAnalysis, analyze_video
from agents.feedback_agent import Feedback, coach
from agents.voice_analysis_agent import VoiceAnalysis, analyze_voice


class Evidence(BaseModel):
    voice_analysis_response: VoiceAnalysis
    facial_expression_response: VisualAnalysis
    content_analysis_response: ContentReview


class Report(Evidence):
    feedback_response: Feedback


class InvalidRecording(Exception):
    pass


def analyze_recording(path: str) -> Report:
    try:
        voice = analyze_voice(path)
        if not voice.transcription.strip():
            raise InvalidRecording("No speech detected. Try a clearer recording.")
        video = analyze_video(path)
    except (ValueError, OSError) as exc:
        raise InvalidRecording("Use a readable MP4 with audio, up to 2 minutes long.") from exc

    model = Together(id=os.getenv("TOGETHER_MODEL") or Together.id, timeout=90, max_retries=1)
    evidence = Evidence(
        voice_analysis_response=voice,
        facial_expression_response=video,
        content_analysis_response=review_content(model, voice.transcription),
    )
    feedback = coach(model, evidence.model_dump_json())
    if not video.visible_frames:
        feedback.scores.body_language_eye_contact = None
    return Report(**dict(evidence), feedback_response=feedback)
