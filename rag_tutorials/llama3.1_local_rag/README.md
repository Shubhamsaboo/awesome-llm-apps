## 💻 Local Lllama-3.1 with RAG
Streamlit app that allows you to chat with any webpage using local Llama-3.1 and Retrieval Augmented Generation (RAG). Page retrieval requires internet access. Embeddings, the vector index and the Llama model run locally.


### Features
- Input a webpage URL
- Ask questions about the content of the webpage
- Get accurate answers using RAG and the Llama-3.1 model running locally on your computer

### How to get Started?

1. Clone the GitHub repository

```bash
git clone https://github.com/Shubhamsaboo/awesome-llm-apps.git
cd awesome-llm-apps/rag_tutorials/llama3.1_local_rag
```
2. Install the required dependencies:

```bash
pip install -r requirements.txt
```
3. Run the Streamlit App
```bash
streamlit run llama3.1_local_rag.py
```

### How it Works?

- The app loads the webpage data using WebBaseLoader and splits it into chunks using RecursiveCharacterTextSplitter.
- It creates Ollama embeddings and a vector store using Chroma.
- The app sets up a RAG (Retrieval-Augmented Generation) chain, which retrieves relevant documents based on the user's question.
- The Llama-3.1 model is called to generate an answer using the retrieved context.
- The app displays the answer to the user's question.



### Index a verified quotation

To ask about one passage from a public W3C or Python reference page, install the optional extractor in the same environment:

```bash
pip install 'webrouter>=0.17'
```

Select **Index a verified quotation with WebRouter**, enter the reference page URL and paste 20–500 characters from the page. The app sends the URL to an extraction service and checks the quotation against the returned text locally. It indexes the verified passage with its source URL. Case and punctuation must match; line breaks and repeated spaces may differ. A failed match stops indexing. Verification establishes that the words appear on the page.

WebRouter uses keyless extraction in this mode and ignores configured provider credentials. The usual Ollama embedding and chat steps still run locally.
