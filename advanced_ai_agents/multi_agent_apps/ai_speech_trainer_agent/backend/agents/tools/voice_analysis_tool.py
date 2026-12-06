import os
import json
import tempfile
import numpy as np
import librosa
from moviepy import VideoFileClip
from faster_whisper import WhisperModel
from agno.tools import tool
from dotenv import load_dotenv

load_dotenv()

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
        if video_clip.audio is None:
            raise ValueError("The video has no audio track.")
        video_clip.audio.write_audiofile(output_audio_path)
    return output_audio_path

def load_whisper_model():
    return WhisperModel("small", device="cpu", compute_type="int8")
    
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

def log_before_call(fc):
    """Pre-hook function that runs before the tool execution"""
    print(f"About to call function with arguments: {fc.arguments}")

def log_after_call(fc):
    """Post-hook function that runs after the tool execution"""
    print(f"Function call completed with result: {fc.result}")

@tool(
    name="analyze_voice_attributes",            # Custom name for the tool (otherwise the function name is used)
    description="Analyzes vocal attributes like clarity, intonation, and pace.",    # Custom description (otherwise the function docstring is used)
    show_result=True,                           # Show result after function call
    stop_after_tool_call=True,                  # Return the result immediately after the tool call and stop the agent
    pre_hook=log_before_call,                   # Hook to run before execution
    post_hook=log_after_call,                   # Hook to run after execution
    cache_results=False,                        # Enable caching of results
    cache_dir="/tmp/agno_cache",                # Custom cache directory
    cache_ttl=3600                              # Cache TTL in seconds (1 hour)
)
def analyze_voice_attributes(file_path: str) -> str:
    """
    Analyzes vocal attributes in an audio file.

    Args:
        file_path: The path to the audio or video file.

    Returns:
        JSON containing the transcribed text, speech rate, pitch variation, and volume consistency.
    """

    _, ext = os.path.splitext(file_path)
    if ext.lower() == '.mp4':
        with tempfile.TemporaryDirectory() as audio_dir:
            audio_path = os.path.join(audio_dir, 'speech.mp3')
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

    # Pitch variation
    pitches, magnitudes = librosa.piptrack(y=y, sr=sr)
    pitch_values = pitches[magnitudes > np.median(magnitudes)]
    pitch_variation = np.std(pitch_values) if pitch_values.size > 0 else 0

    # Volume consistency
    rms = librosa.feature.rms(y=y)[0]
    volume_consistency = np.std(rms)

    return json.dumps({
        "transcription": transcription,
        "speech_rate_wpm": str(round(speech_rate, 2)),
        "pitch_variation": str(round(pitch_variation, 2)),
        "volume_consistency": str(round(volume_consistency, 4))
    })
