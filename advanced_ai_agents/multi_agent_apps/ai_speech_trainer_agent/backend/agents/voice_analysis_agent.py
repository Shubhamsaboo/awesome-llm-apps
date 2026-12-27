"""Keep the original transcription and measurements out of model-generated JSON."""

from pydantic import BaseModel, FiniteFloat

from agents.tools.voice_analysis_tool import analyze_voice_attributes


class VoiceAnalysis(BaseModel):
    transcription: str
    speech_rate_wpm: FiniteFloat
    pitch_variation: FiniteFloat
    volume_consistency: FiniteFloat


def analyze_voice(path: str) -> VoiceAnalysis:
    data = analyze_voice_attributes.entrypoint(path)
    return VoiceAnalysis.model_validate_json(data)
