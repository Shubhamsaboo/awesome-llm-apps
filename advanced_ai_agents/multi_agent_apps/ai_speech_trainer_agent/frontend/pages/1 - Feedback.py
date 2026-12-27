import plotly.graph_objects as go
import streamlit as st

from page_congif import render_page_config

render_page_config()
report = st.session_state.get("response")
if not report:
    st.info("Upload and analyze a recording to see your feedback.")
    st.page_link("Home.py", label="Upload a video", icon="📽️")
    st.stop()

feedback = report["feedback_response"]
criteria = {
    "content_organization": "Content & organization",
    "delivery_vocal_quality": "Vocal delivery",
    "body_language_eye_contact": "Visual delivery",
    "audience_engagement": "Audience engagement",
    "language_clarity": "Language & clarity",
}
scores = {
    label: feedback["scores"][key]
    for key, label in criteria.items()
    if feedback["scores"][key] is not None
}
total = sum(scores.values())

summary, chart = st.columns(2)
with summary:
    st.subheader("🧾 Evaluation summary")
    st.write(feedback["interpretation"])
    st.info(feedback["feedback_summary"])
    for label, score in scores.items():
        st.progress(score / 5, text=f"{label} · {score}/5")
    if len(scores) < len(criteria):
        st.caption("Visual delivery was not scored. It is excluded from the total.")
    st.markdown(f"**Total {total}/{5 * len(scores)}** · Average {total / len(scores):.2f}/5")

with chart:
    st.subheader("📊 Performance")
    figure = go.Figure(go.Scatterpolar(r=list(scores.values()), theta=list(scores), fill="toself"))
    figure.update_layout(polar=dict(radialaxis=dict(visible=True, range=[0, 5])), showlegend=False)
    st.plotly_chart(figure, use_container_width=True)

for column, key, heading in zip(
    st.columns(3),
    ["strengths", "weaknesses", "suggestions"],
    ["Strengths", "Areas to improve", "Next rehearsal"],
):
    with column:
        st.subheader(heading)
        for item in feedback[key]:
            st.write("• " + item)

with st.expander("Transcript and delivery details"):
    voice = report["voice_analysis_response"]
    st.text(voice["transcription"])
    st.write(f"Words per minute: {voice['speech_rate_wpm']}")
    st.write(f"Pitch variation: {voice['pitch_variation']} Hz")
    st.write(f"Volume variation: {voice['volume_consistency']}")
    st.write("Filler word counts", report["content_analysis_response"]["filler_words"])
    timeline = report["facial_expression_response"]["emotion_timeline"]
    if timeline:
        st.caption("Expression labels are model estimates.")
        st.dataframe(timeline)
