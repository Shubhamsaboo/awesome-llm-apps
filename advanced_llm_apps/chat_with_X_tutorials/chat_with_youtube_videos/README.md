## 📽️ Chat with YouTube Videos 

### 🎓 FREE Step-by-Step Tutorial 
**👉 [Click here to follow our complete step-by-step tutorial](https://www.theunwindai.com/p/build-an-llm-app-with-rag-to-chat-with-youtube-videos) and learn how to build this from scratch with detailed code walkthroughs, explanations, and best practices.**

LLM app with RAG to chat with YouTube Videos with OpenAI's gpt-4o, mem0/embedchain as memory and the youtube-transcript-api. The app uses Retrieval Augmented Generation (RAG) to provide accurate answers to questions based on the content of the uploaded video.

### Features

- Input a YouTube video URL
- Ask questions about the content of the video
- Get accurate answers using RAG and the selected LLM

### How to get Started?

1. Clone the GitHub repository

```bash
git clone https://github.com/Shubhamsaboo/awesome-llm-apps.git
cd awesome-llm-apps/chat_with_X_tutorials/chat_with_youtube_videos
```
2. Install the required dependencies:

```bash
pip install -r requirements.txt
```
3. Get your OpenAI API Key

- Sign up for an [OpenAI account](https://platform.openai.com/) (or the LLM provider of your choice) and obtain your API key.

4. Run the Streamlit App
```bash
streamlit run chat_youtube.py
```

### Offline transcript checks

The app uses the instance-based `list()` and `fetch()` API provided by the pinned
`youtube-transcript-api` version. Transcripts are fetched directly and passed to
Embedchain as text, so an Embedchain YouTube loader extra is not needed.

After installing the requirements, run:

```bash
python -m unittest -v test_transcript_sdk
```

These tests run the real transcript SDK with offline HTTP responses, covering
English selection, fallback captions, and unavailable transcripts. They do not
call YouTube, an embedding service, or a language model.
