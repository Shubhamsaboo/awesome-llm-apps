## 📄 Chat with PDF 

### 🎓 FREE Step-by-Step Tutorial 
**👉 [Click here to follow our complete step-by-step tutorial](https://www.theunwindai.com/p/build-an-llm-app-with-rag-using-llama-3-2-running-locally) and learn how to build this from scratch with detailed code walkthroughs, explanations, and best practices.**

LLM app with RAG to chat with PDF in just 30 lines of Python Code. The app uses Retrieval Augmented Generation (RAG) to provide accurate answers to questions based on the content of the uploaded PDF.

### Features

- Upload a PDF document
- Ask questions about the content of the PDF
- Get accurate answers using RAG and the selected LLM
- Reuse the current PDF index across questions in the OpenAI and Llama 3 demos,
  avoiding repeated document parsing and embedding on Streamlit reruns.

The automatic-upload demos keep one index per browser session. Changing the PDF
contents or OpenAI key creates a fresh index; a failed upload does not replace the
last successfully loaded document. The Llama 3.2 demo retains its manual **Add to
Knowledge Base** button and supports adding documents to the same session. All
three demos stage a complete, closed PDF file for ingestion and remove that
temporary upload afterward, including when the loader fails.

### How to get Started?

1. Clone the GitHub repository

```bash
git clone https://github.com/Shubhamsaboo/awesome-llm-apps.git
cd awesome-llm-apps/chat_with_X_tutorials/chat_with_pdf
```
2. Install the required dependencies

```bash
pip install -r requirements.txt
```
3. Get your OpenAI API Key

- Sign up for an [OpenAI account](https://platform.openai.com/) (or the LLM provider of your choice) and obtain your API key.

4. Run the Streamlit App
```bash
streamlit run chat_pdf.py
```
### Interactive Application Demo
https://github.com/Shubhamsaboo/awesome-llm-apps/assets/31396011/12bdfc11-c877-4fc7-9e70-63f21d2eb977

### Offline regression tests

From this directory, run:

```bash
python -m unittest test_pdf_session -v
```

These tests execute all three Streamlit entry points with real temporary files
and mocked Streamlit/Embedchain boundaries. They cover index reuse, changed
uploads and credentials, session isolation, ingestion failure and retry, complete
file reads, and cleanup. They do not require API keys or a running Ollama service.

