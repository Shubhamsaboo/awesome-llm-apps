import requests
import streamlit as st

from page_congif import render_page_config

render_page_config()


def clear_report():
    st.session_state.pop("response", None)


left, right = st.columns([2, 1])
with left:
    recording = st.file_uploader(
        "Upload an MP4 with speech (up to 2 minutes and 100 MB)",
        type=["mp4"],
        on_change=clear_report,
    )
    if recording is not None:
        st.video(recording.getvalue(), format="video/mp4")
        st.caption(
            "Video stays on this machine. Together receives the transcript and measurements."
        )
        if st.button("Analyze video", type="primary"):
            clear_report()
            with st.spinner("Transcribing and reviewing your speech..."):
                try:
                    response = requests.post(
                        "http://127.0.0.1:8000/analyze",
                        files={"video": ("speech.mp4", recording.getvalue(), "video/mp4")},
                        timeout=(5, 600),
                    )
                    if response.ok:
                        st.session_state.response = response.json()
                    else:
                        detail = response.json().get("detail")
                        st.error(
                            detail
                            if isinstance(detail, str)
                            else "Check the recording and try again."
                        )
                except requests.Timeout:
                    st.error("Analysis timed out. Try a shorter clip.")
                except requests.RequestException:
                    st.error("Check that the Speech Trainer API is running on port 8000.")

with right:
    st.subheader("📝 Transcript")
    report = st.session_state.get("response")
    if report:
        voice = report["voice_analysis_response"]
        st.text(voice["transcription"])
        st.metric("Words per minute", round(voice["speech_rate_wpm"]))
        video = report["facial_expression_response"]
        st.caption(
            f"Face visible in {video['visible_frames']} of {video['sampled_frames']} samples."
        )
        st.page_link("pages/1 - Feedback.py", label="View feedback", icon="📊")
    else:
        st.info("Analyze a recording to see your transcript and feedback.")
