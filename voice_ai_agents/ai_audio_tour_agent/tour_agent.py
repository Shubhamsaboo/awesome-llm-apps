"""Gemini-powered research, script assembly, and text-to-speech for AI Audio Tour Agent."""

from __future__ import annotations

import asyncio
import base64
import io
import os
import re
import wave
from typing import Iterable

from google import genai
from google.genai import types

DEFAULT_TEXT_MODEL = "gemini-helium"
DEFAULT_TTS_MODEL = "gemini-3.8-flash-tts"
DEFAULT_TTS_VOICE = "Kore"
WORDS_PER_MINUTE = 150
MAX_TTS_CHARS = 2500
DEFAULT_PCM_RATE = 24000

TOPICS: dict[str, str] = {
    "Architecture": "notable buildings, architectural styles, urban design, and visual details to look for",
    "History": "key historical events, landmarks, people, and lesser-known stories",
    "Culture": "local traditions, arts, everyday life, customs, and cultural venues",
    "Culinary": "signature local dishes, markets, food traditions, and memorable places to eat",
}

VOICE_STYLES: dict[str, str] = {
    "Friendly & Casual": "warm, conversational, and relaxed, like a knowledgeable friend walking beside the listener",
    "Professional & Detailed": "clear, composed, and informative, like a seasoned museum or city guide",
    "Enthusiastic & Energetic": "upbeat, vivid, and lively, bringing stories and sights to life with energy",
}

TTS_VOICES = ("Kore", "Aoede", "Charon", "Puck", "Fenrir", "Leda")


def get_text_model() -> str:
    return (os.getenv("GEMINI_MODEL") or "").strip() or DEFAULT_TEXT_MODEL


def get_tts_model() -> str:
    return (os.getenv("GEMINI_TTS_MODEL") or "").strip() or DEFAULT_TTS_MODEL


def get_tts_voice() -> str:
    return (os.getenv("GEMINI_TTS_VOICE") or "").strip() or DEFAULT_TTS_VOICE


def _create_client(api_key: str, *, api_version: str | None = None) -> genai.Client:
    kwargs: dict[str, object] = {"api_key": api_key}
    if api_version:
        kwargs["http_options"] = {"api_version": api_version}
    return genai.Client(**kwargs)


async def _research_topic(
    aclient,
    model: str,
    location: str,
    topic: str,
    word_budget: int,
) -> str:
    focus = TOPICS[topic]
    prompt = (
        f"You are researching the {topic.lower()} section of a walking audio tour for {location}.\n"
        f"Focus on: {focus}.\n"
        f"Target length: about {word_budget} words.\n"
        "Write natural spoken prose with concrete local details. "
        "Do not include headings, bullet lists, markdown formatting, URLs, or citations."
    )
    response = await aclient.models.generate_content(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())],
        ),
    )
    text = (response.text or "").strip()
    if not text:
        raise RuntimeError(f"Gemini returned empty {topic.lower()} research for {location}.")
    return text


async def _assemble_tour(
    aclient,
    model: str,
    location: str,
    interests: list[str],
    duration_minutes: int,
    voice_style: str,
    sections: dict[str, str],
) -> str:
    style_desc = VOICE_STYLES.get(voice_style, VOICE_STYLES["Friendly & Casual"])
    target_words = duration_minutes * WORDS_PER_MINUTE
    notes = "\n\n".join(f"[{topic}]\n{sections[topic]}" for topic in interests)

    prompt = (
        f"Write a cohesive self-guided audio tour script for {location}.\n"
        f"Duration: about {duration_minutes} minutes (~{target_words} words).\n"
        f"Tone: {voice_style} — {style_desc}.\n"
        f"Topics to cover in order: {', '.join(interests)}.\n\n"
        "Requirements:\n"
        "- Open with a brief welcome and close with a short send-off.\n"
        "- Blend the researched notes below into one natural spoken narrative with smooth walking transitions.\n"
        "- Plain spoken paragraphs only: no headings, bullet points, stage directions, markdown, or URLs.\n\n"
        f"Researched notes:\n{notes}"
    )
    response = await aclient.models.generate_content(model=model, contents=prompt)
    script = (response.text or "").strip()
    if not script:
        raise RuntimeError(f"Gemini returned an empty tour script for {location}.")
    return script


async def generate_tour_script(
    location: str,
    interests: Iterable[str],
    duration_minutes: int,
    api_key: str,
    voice_style: str = "Friendly & Casual",
) -> str:
    """Research selected topics in parallel and assemble a spoken audio-tour script."""
    selected = [topic for topic in TOPICS if topic in set(interests)]
    if not selected:
        raise ValueError("Select at least one tour interest.")

    model = get_text_model()
    total_words = max(1, int(duration_minutes)) * WORDS_PER_MINUTE
    words_per_section = max(80, total_words // len(selected))

    async with _create_client(api_key).aio as aclient:
        tasks = [
            asyncio.create_task(
                _research_topic(aclient, model, location, topic, words_per_section)
            )
            for topic in selected
        ]
        try:
            results = await asyncio.gather(*tasks)
        except BaseException:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            raise

        sections = dict(zip(selected, results))
        return await _assemble_tour(
            aclient,
            model,
            location,
            selected,
            int(duration_minutes),
            voice_style,
            sections,
        )


def split_for_tts(text: str, max_chars: int = MAX_TTS_CHARS) -> list[str]:
    """Split a long script into natural chunks within the TTS character budget."""
    cleaned = text.strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    chunks: list[str] = []
    current = ""
    for paragraph in re.split(r"\n\s*\n", cleaned):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        pieces = (
            [paragraph]
            if len(paragraph) <= max_chars
            else re.split(r"(?<=[.!?])\s+", paragraph)
        )
        for piece in pieces:
            piece = piece.strip()
            if not piece:
                continue
            while len(piece) > max_chars:
                cut = piece.rfind(" ", 0, max_chars)
                cut = cut if cut > 0 else max_chars
                if current:
                    chunks.append(current)
                    current = ""
                chunks.append(piece[:cut].strip())
                piece = piece[cut:].strip()
            candidate = f"{current}\n\n{piece}" if current else piece
            if len(candidate) <= max_chars:
                current = candidate
            else:
                if current:
                    chunks.append(current)
                current = piece
    if current:
        chunks.append(current)
    return chunks


def _extract_audio_part(response) -> tuple[bytes, str]:
    candidates = getattr(response, "candidates", None) or []
    parts = getattr(response, "parts", None)
    if not parts and candidates:
        content = getattr(candidates[0], "content", None)
        parts = getattr(content, "parts", None) or []

    for part in parts or []:
        inline = getattr(part, "inline_data", None)
        if inline and inline.data:
            data = base64.b64decode(inline.data) if isinstance(inline.data, str) else bytes(inline.data)
            return data, (getattr(inline, "mime_type", None) or "")
    raise RuntimeError("Gemini TTS did not return audio data.")


def _decode_pcm(data: bytes, mime_type: str) -> tuple[bytes, tuple[int, int, int]]:
    if data.startswith(b"RIFF"):
        with wave.open(io.BytesIO(data), "rb") as reader:
            params = (reader.getnchannels(), reader.getsampwidth(), reader.getframerate())
            return reader.readframes(reader.getnframes()), params

    match = re.search(r"rate=(\d+)", mime_type)
    rate = int(match.group(1)) if match else DEFAULT_PCM_RATE
    return data, (1, 2, rate)


def _encode_wav(pcm_chunks: list[bytes], params: tuple[int, int, int]) -> bytes:
    channels, sample_width, sample_rate = params
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(channels)
        writer.setsampwidth(sample_width)
        writer.setframerate(sample_rate)
        for pcm in pcm_chunks:
            writer.writeframes(pcm)
    return buffer.getvalue()


def synthesize_speech(
    script: str,
    api_key: str,
    voice_style: str = "Friendly & Casual",
    voice_name: str | None = None,
) -> bytes:
    """Convert a tour script into a single WAV audio recording using Gemini TTS."""
    chunks = split_for_tts(script)
    if not chunks:
        raise ValueError("Cannot synthesize speech from an empty tour script.")

    style_desc = VOICE_STYLES.get(voice_style, VOICE_STYLES["Friendly & Casual"])
    selected_voice = (voice_name or "").strip() or get_tts_voice()
    tts_model = get_tts_model()

    config = types.GenerateContentConfig(
        response_modalities=["AUDIO"],
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=selected_voice)
            )
        ),
    )

    pcm_chunks: list[bytes] = []
    audio_params: tuple[int, int, int] | None = None

    with _create_client(api_key, api_version="v1beta") as client:
        for chunk in chunks:
            prompt = (
                f"Read the following audio tour script verbatim in a {style_desc} tone. "
                "Do not add extra commentary.\n\n"
                f"{chunk}"
            )
            response = client.models.generate_content(
                model=tts_model,
                contents=prompt,
                config=config,
            )
            raw_bytes, mime_type = _extract_audio_part(response)
            pcm, params = _decode_pcm(raw_bytes, mime_type)
            if audio_params is None:
                audio_params = params
            elif params != audio_params:
                raise RuntimeError(
                    f"Inconsistent audio format across TTS chunks: {params} != {audio_params}"
                )
            pcm_chunks.append(pcm)

    return _encode_wav(pcm_chunks, audio_params or (1, 2, DEFAULT_PCM_RATE))
