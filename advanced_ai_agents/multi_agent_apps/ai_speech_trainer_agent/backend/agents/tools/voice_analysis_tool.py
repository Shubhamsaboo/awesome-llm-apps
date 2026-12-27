import os
import json
import tempfile
import numpy as np
import librosa
from moviepy import VideoFileClip
from faster_whisper import WhisperModel
from agno.tools import tool


def extract_audio_from_video(video_path: str, output_audio_path: str) -> str:
    """
    Extracts audio from a video file and saves it as an audio file.

    Args:
        video_path: Path to the input video file.
        output_audio_path: Path to save the extracted audio file.

    Returns:
        Path to the extracted audio file.
    """
    with VideoFileClip(video_path) as video_clip:
        if not video_clip.duration or not 0 < float(video_clip.duration) <= 120:
            raise ValueError("Video duration must be between 0 and 120 seconds.")
        if video_clip.audio is None:
            raise ValueError("The video has no audio track.")
        video_clip.audio.write_audiofile(output_audio_path, fps=16000, logger=None)
    return output_audio_path


def load_whisper_model():
    return WhisperModel(os.getenv("WHISPER_MODEL") or "small", device="cpu", compute_type="int8")


def transcribe_audio(audio_file):
    """
    Transcribe the audio file using faster-whisper.

    Returns:
        str: Transcribed text, or an empty string if no speech was recognized.
    """
    if not audio_file or not os.path.exists(audio_file):
        raise FileNotFoundError("No audio file exists at the specified path.")

    model = load_whisper_model()
    segments, _ = model.transcribe(audio_file)
    return " ".join(segment.text for segment in segments).strip()


@tool
def analyze_voice_attributes(file_path: str) -> str:
    """
    Analyzes vocal attributes in an audio file.

    Args:
        file_path: The path to the audio or video file.

    Returns:
        JSON containing the transcribed text, speech rate, pitch variation, and volume consistency.
    """

    _, ext = os.path.splitext(file_path)
    if ext.lower() == ".mp4":
        with tempfile.TemporaryDirectory() as audio_dir:
            audio_path = os.path.join(audio_dir, "speech.wav")
            extract_audio_from_video(file_path, audio_path)
            return analyze_audio(audio_path)
    return analyze_audio(file_path)


def analyze_audio(audio_path: str) -> str:
    y, sr = librosa.load(audio_path, sr=16000)
    duration = librosa.get_duration(y=y, sr=sr)
    if not np.isfinite(duration) or duration <= 0:
        raise ValueError("Audio duration must be finite and greater than zero.")

    transcription = transcribe_audio(audio_path)
    speech_rate = len(transcription.split()) / (duration / 60.0)  # words per minute

    # Estimate one fundamental frequency per voiced frame. Taking the
    # spread of all spectral peaks also counts harmonics as pitch changes.
    frequencies, voiced, _ = librosa.pyin(y, fmin=65, fmax=500, sr=sr)
    pitches = frequencies[voiced & np.isfinite(frequencies)]
    pitch_variation = float(np.std(pitches)) if pitches.size else 0.0

    # Volume consistency
    rms = librosa.feature.rms(y=y)[0]
    volume_consistency = np.std(rms)

    return json.dumps(
        {
            "transcription": transcription,
            "speech_rate_wpm": str(round(speech_rate, 2)),
            "pitch_variation": str(round(pitch_variation, 2)),
            "volume_consistency": str(round(volume_consistency, 4)),
        }
    )
