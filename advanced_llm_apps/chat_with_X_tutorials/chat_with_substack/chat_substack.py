import streamlit as st
from embedchain import App
import tempfile

# Define the embedchain_bot function
def embedchain_bot(db_path, api_key):
    return App.from_config(
        config={
            "llm": {"provider": "openai", "config": {"model": "gpt-5.6-sol", "temperature": 0.5, "api_key": api_key}},
            "vectordb": {"provider": "chroma", "config": {"dir": db_path}},
            "embedder": {"provider": "openai", "config": {"api_key": api_key}},
        }
    )

st.title("Chat with Substack Newsletter 📝")
st.caption("This app allows you to chat with Substack newsletter using OpenAI API")

# Get OpenAI API key from user
openai_access_token = st.text_input("OpenAI API Key", type="password")

if openai_access_token:
    # Get the Substack blog URL from the user
    substack_url = st.text_input("Enter Substack Newsletter URL", type="default")

    if substack_url:
        source = (openai_access_token, substack_url)
        reload_requested = st.button("Reload newsletter")
        if st.session_state.get("substack_source") != source or reload_requested:
            db_path = tempfile.mkdtemp()
            app = embedchain_bot(db_path, openai_access_token)
            app.add(substack_url, data_type='substack')
            # Cache only successfully loaded indexes in this user's session.
            st.session_state.substack_app = app
            st.session_state.substack_source = source

        app = st.session_state.substack_app
        st.success(f"Added {substack_url} to knowledge base!")

        # Ask a question about the Substack blog
        query = st.text_input("Ask any question about the substack newsletter!")

        # Query the Substack blog
        if query:
            result = app.query(query)
            st.write(result)
