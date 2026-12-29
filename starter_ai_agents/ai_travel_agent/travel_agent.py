import os
from datetime import date, timedelta

import streamlit as st
from dotenv import load_dotenv

from itinerary import build_agents, plan_trip, to_ics

load_dotenv()

st.title("🛫 AI Travel Agent")
st.caption("One agent researches your trip. A second turns the notes into a day-by-day plan.")

provider = st.sidebar.radio("Run with", ["OpenAI", "Ollama (local)"])
api_key = None
if provider == "OpenAI":
    typed_key = st.sidebar.text_input("OpenAI API key", type="password", help="Or set OPENAI_API_KEY in .env")
    api_key = (typed_key or os.getenv("OPENAI_API_KEY") or "").strip() or None

with st.form("trip"):
    destination = st.text_input("Where to?", placeholder="Lisbon, Portugal").strip()
    start = st.date_input("Start date", value=date.today() + timedelta(days=30))
    num_days = st.number_input("Days", min_value=1, max_value=14, value=3)
    interests = st.text_input("Interests (optional)", placeholder="food, architecture, easy walks").strip()
    submitted = st.form_submit_button("Plan my trip", type="primary")

if submitted:
    st.session_state.pop("result", None)
    if not destination:
        st.warning("Enter a destination.")
    elif provider == "OpenAI" and not api_key:
        st.warning("Enter your OpenAI API key in the sidebar.")
    else:
        try:
            with st.spinner("Researching and planning..."):
                agents = build_agents(provider, api_key)
                research, plan = plan_trip(*agents, destination, num_days, start, interests)
            # Keep event IDs stable when downloading the same plan again.
            calendar_data = to_ics(plan, start)
            st.session_state["result"] = (destination, start, research, plan, calendar_data)
        except Exception as error:
            st.error(f"Could not plan this trip. {error}")

if "result" in st.session_state:
    destination, start, research, plan, calendar_data = st.session_state["result"]
    st.header(destination)
    st.write(plan.summary)
    for offset, day in enumerate(plan.days):
        st.subheader(f"Day {offset + 1}: {day.title}")
        st.caption(f"{start + timedelta(days=offset):%A, %d %B %Y}")
        st.markdown(f"**Morning:** {day.morning}\n\n**Afternoon:** {day.afternoon}\n\n**Evening:** {day.evening}")
    with st.expander("Research notes and sources"):
        st.markdown(research)
    st.download_button("Download calendar (.ics)", calendar_data, "itinerary.ics", "text/calendar")
