"""Validate visual observations before passing them to the report."""

from pydantic import BaseModel, PositiveInt

from agents.tools.facial_expression_tool import analyze_facial_expressions


class Expression(BaseModel):
    timestamp: float
    emotion: str


class VisualAnalysis(BaseModel):
    sampled_frames: PositiveInt
    visible_frames: int
    emotion_timeline: list[Expression]


def analyze_video(path: str) -> VisualAnalysis:
    return VisualAnalysis.model_validate(analyze_facial_expressions(path))
