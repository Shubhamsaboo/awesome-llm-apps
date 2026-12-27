"""Streamlit app for the Gemini-powered Self-Guided AI Audio Tour Agent."""

from __future__ import annotations

import asyncio
import os
import re

import streamlit as st

from tour_agent import (
    TOPICS,
    TTS_VOICES,
    VOICE_STYLES,
    generate_tour_script,
    get_tts_voice,
    synthesize_speech,
)


def _run_async(coro):
    try:
        return asyncio.run(coro)
    except RuntimeError:
        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(coro)
        finally:
            loop.close()


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_")
    return slug or "audio"


st.set_page_config(
    page_title="AI Audio Tour Agent",
    page_icon="🎧",
    layout="wide",
    initial_sidebar_state="expanded",
)

with st.sidebar:
    st.header("Settings")
    api_key_input = st.text_input(
        "Gemini API Key",
        type="password",
        help="Get a key from Google AI Studio, or set GEMINI_API_KEY in your environment.",
    )
    default_voice = get_tts_voice()
    voice_options = list(TTS_VOICES) if default_voice in TTS_VOICES else [default_voice, *TTS_VOICES]
    voice_name = st.selectbox(
        "Narrator Voice",
        options=voice_options,
        index=voice_options.index(default_voice),
    )

api_key = (
    api_key_input.strip()
    or (os.getenv("GEMINI_API_KEY") or "").strip()
    or (os.getenv("GOOGLE_API_KEY") or "").strip()
)

st.title("🎧 AI Audio Tour Agent")
st.caption("Generate a self-guided walking audio tour for any place using Gemini.")

col1, col2 = st.columns([2, 1])

with col1:
    location = st.text_input(
        "Location",
        placeholder="e.g., Colosseum in Rome, Kyoto's Gion District, Central Park...",
    )
    interests = st.multiselect(
        "Interests",
        options=list(TOPICS),
        default=["History", "Architecture"],
    )

with col2:
    duration = st.slider(
        "Tour Duration (minutes)",
        min_value=5,
        max_value=60,
        value=10,
        step=5,
    )
    voice_style = st.selectbox(
        "Guide Style",
        options=list(VOICE_STYLES),
    )

if st.button("Generate Tour", type="primary"):
    if not api_key:
        st.error("Enter a Gemini API key in the sidebar or set GEMINI_API_KEY.")
    elif not location.strip():
        st.error("Enter a location to explore.")
    elif not interests:
        st.error("Select at least one interest.")
    else:
        try:
            with st.spinner(f"Researching and writing your tour of {location.strip()}..."):
                script = _run_async(
                    generate_tour_script(
                        location=location.strip(),
                        interests=interests,
                        duration_minutes=duration,
                        api_key=api_key,
                        voice_style=voice_style,
                    )
                )

            with st.expander("Tour Script", expanded=True):
                st.write(script)

            with st.spinner("Generating audio narration with Gemini TTS..."):
                audio_bytes = synthesize_speech(
                    script=script,
                    api_key=api_key,
                    voice_style=voice_style,
                    voice_name=voice_name,
                )

            st.subheader("Listen to Your Tour")
            st.audio(audio_bytes, format="audio/wav")
            st.download_button(
                label="Download Audio Tour (.wav)",
                data=audio_bytes,
                file_name=f"{_slugify(location)}_tour.wav",
                mime="audio/wav",
            )
        except Exception as exc:
            st.error(f"Could not generate the audio tour: {exc}")
