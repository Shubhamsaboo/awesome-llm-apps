# Import necessary libraries
import streamlit as st
from embedchain import App
from pdf_session import get_pdf_app

# Define the embedchain_bot function
def embedchain_bot(db_path):
    return App.from_config(
        config={
            "llm": {"provider": "ollama", "config": {"model": "llama3:instruct", "max_tokens": 250, "temperature": 0.5, "stream": True, "base_url": 'http://localhost:11434'}},
            "vectordb": {"provider": "chroma", "config": {"dir": db_path}},
            "embedder": {"provider": "ollama", "config": {"model": "llama3:instruct", "base_url": 'http://localhost:11434'}},
        }
    )

st.title("Chat with PDF")
st.caption("This app allows you to chat with a PDF using Llama3 running locally wiht Ollama!")

# Upload a PDF file
pdf_file = st.file_uploader("Upload a PDF file", type="pdf")

# If a PDF file is uploaded, add it to the knowledge base
if pdf_file:
    app = get_pdf_app(pdf_file, st.session_state, embedchain_bot, configuration="ollama:llama3:instruct")
    st.success(f"Added {pdf_file.name} to knowledge base!")

# Ask a question about the PDF
prompt = st.text_input("Ask a question about the PDF", disabled=pdf_file is None)
# Display the answer
if prompt and pdf_file:
    answer = app.chat(prompt)
    st.write(answer)
