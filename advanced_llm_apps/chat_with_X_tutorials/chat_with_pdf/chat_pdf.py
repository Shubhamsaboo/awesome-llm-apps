import streamlit as st
from embedchain import App
from pdf_session import get_pdf_app

def embedchain_bot(db_path, api_key):
    return App.from_config(
        config={
            "llm": {"provider": "openai", "config": {"api_key": api_key}},
            "vectordb": {"provider": "chroma", "config": {"dir": db_path}},
            "embedder": {"provider": "openai", "config": {"api_key": api_key}},
        }
    )

st.title("Chat with PDF")

openai_access_token = st.text_input("OpenAI API Key", type="password")

if openai_access_token:
    pdf_file = st.file_uploader("Upload a PDF file", type="pdf")

    if pdf_file:
        app = get_pdf_app(
            pdf_file, st.session_state,
            lambda db_path: embedchain_bot(db_path, openai_access_token),
            configuration="openai:" + openai_access_token,
        )
        st.success(f"Added {pdf_file.name} to knowledge base!")

    prompt = st.text_input("Ask a question about the PDF", disabled=pdf_file is None)

    if prompt and pdf_file:
        answer = app.chat(prompt)
        st.write(answer)
