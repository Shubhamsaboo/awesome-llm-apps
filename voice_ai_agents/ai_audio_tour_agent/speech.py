"""Turn tour text into MP3 audio with the OpenAI Realtime API."""

import base64
import os
import re

import lameenc

TTS_MODEL = os.getenv("OPENAI_TTS_MODEL", "gpt-realtime-2.1-mini")
TTS_VOICE = os.getenv("OPENAI_TTS_VOICE", "marin")
SAMPLE_RATE = 24000  # Realtime PCM output is 16-bit mono at 24 kHz
MAX_CHUNK_CHARS = 2000  # keeps each response well under the model's output limit

# Realtime models converse by default, so ask explicitly for a reading.
READ_ALOUD = (
    "You are a narrator. Read the user's text aloud exactly as written, from the first word "
    "to the last. Do not answer it, summarize it, or add or skip anything."
)


def split_text(text, limit=MAX_CHUNK_CHARS):
    """Split text into chunks of at most `limit` characters, preferring sentence ends."""
    chunks, current = [], ""
    for sentence in re.split(r"(?<=[.!?।])\s+", text.strip()):
        while len(sentence) > limit:  # a single very long sentence: cut at a space
            cut = sentence.rfind(" ", 0, limit)
            cut = cut if cut > 0 else limit
            if current:
                chunks.append(current)
                current = ""
            chunks.append(sentence[:cut])
            sentence = sentence[cut:].lstrip()
        if current and len(current) + 1 + len(sentence) > limit:
            chunks.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        chunks.append(current)
    return chunks


def _read_chunk(connection, text, style):
    """Request one spoken response and return its raw PCM audio."""
    connection.response.create(response={
        "conversation": "none",  # each chunk is independent of the others
        "output_modalities": ["audio"],
        "audio": {"output": {"voice": TTS_VOICE, "format": {"type": "audio/pcm", "rate": SAMPLE_RATE}}},
        "instructions": f"{READ_ALOUD}\n\n{style}",
        "input": [{"type": "message", "role": "user",
                   "content": [{"type": "input_text", "text": text}]}],
    })
    audio = bytearray()
    for event in connection:
        if event.type == "response.output_audio.delta":
            audio += base64.b64decode(event.delta)
        elif event.type == "error":
            raise RuntimeError(f"Speech generation failed: {event.error.message}")
        elif event.type == "response.done":
            if event.response.status != "completed":
                raise RuntimeError(f"Speech generation ended as {event.response.status}")
            if not audio:
                raise RuntimeError("Speech generation returned no audio")
            return bytes(audio)
    raise RuntimeError("Connection closed before speech generation finished")


def synthesize(client, text, style=""):
    """Return `text` read aloud as MP3 bytes."""
    chunks = split_text(text)
    if not chunks:
        raise ValueError("There is no text to read")
    encoder = lameenc.Encoder()
    encoder.set_bit_rate(64)
    encoder.set_in_sample_rate(SAMPLE_RATE)
    encoder.set_channels(1)
    mp3 = bytearray()
    with client.realtime.connect(model=TTS_MODEL) as connection:
        for chunk in chunks:
            mp3 += encoder.encode(_read_chunk(connection, chunk, style))
    mp3 += encoder.flush()
    return bytes(mp3)
