from typing import List, Dict, Optional
from pathlib import Path
import base64
import hashlib
import io
import os
import re
import wave
from firecrawl import FirecrawlApp
from qdrant_client import QdrantClient
from qdrant_client.http import models
from qdrant_client.http.models import Distance, VectorParams
from fastembed import TextEmbedding
from agents import Agent, OpenAIProvider, RunConfig, Runner
from openai import AsyncOpenAI
import tempfile
import uuid
from datetime import datetime
import time
import streamlit as st
from dotenv import load_dotenv
import asyncio

load_dotenv()

DEFAULT_OPENAI_MODEL = "gpt-6-luna"
DEFAULT_OPENAI_TTS_MODEL = "gpt-realtime-2.1-mini"
REALTIME_SAMPLE_RATE = 24000
MAX_TTS_CHUNK_CHARS = 2000
REALTIME_VOICES = [
    "alloy",
    "ash",
    "ballad",
    "cedar",
    "coral",
    "echo",
    "marin",
    "sage",
    "shimmer",
    "verse",
]
READ_ALOUD_PROMPT = (
    "You are a narrator. Read the user's text aloud exactly as written, from the first word "
    "to the last. Do not answer it, summarize it, or add or skip anything."
)


def get_openai_model_id() -> str:
    """Return the configured OpenAI chat/agent model ID with a current default."""
    return os.getenv("OPENAI_MODEL", "").strip() or DEFAULT_OPENAI_MODEL


def get_tts_model_id() -> str:
    """Return the configured OpenAI Realtime speech model ID with a current default."""
    return os.getenv("OPENAI_TTS_MODEL", "").strip() or DEFAULT_OPENAI_TTS_MODEL


def split_speech_text(text: str, limit: int = MAX_TTS_CHUNK_CHARS) -> List[str]:
    """Split text into chunks of at most `limit` characters, preferring sentence ends."""
    cleaned = text.strip()
    if not cleaned:
        return []
    chunks: List[str] = []
    current = ""
    for sentence in re.split(r"(?<=[.!?])\s+", cleaned):
        while len(sentence) > limit:
            cut = sentence.rfind(" ", 0, limit)
            cut = cut if cut > 0 else limit
            if current:
                chunks.append(current)
                current = ""
            chunks.append(sentence[:cut])
            sentence = sentence[cut:].lstrip()
        if current and len(current) + 1 + len(sentence) > limit:
            chunks.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        chunks.append(current)
    return chunks


def pcm16_to_wav(pcm_bytes: bytes, sample_rate: int = REALTIME_SAMPLE_RATE) -> bytes:
    """Wrap raw 16-bit mono PCM bytes from the Realtime API in a WAV container."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(pcm_bytes)
    return buffer.getvalue()


async def synthesize_speech_realtime(
    client: AsyncOpenAI,
    text: str,
    voice: str,
    instructions: str = "",
    model: Optional[str] = None,
) -> bytes:
    """Synthesize speech via the OpenAI Realtime API and return WAV audio bytes."""
    chunks = split_speech_text(text)
    if not chunks:
        raise ValueError("There is no text to read aloud.")

    tts_model = (model or "").strip() or get_tts_model_id()
    selected_voice = voice if voice in REALTIME_VOICES else "coral"
    combined_instructions = (
        f"{READ_ALOUD_PROMPT}\n\n{instructions.strip()}"
        if instructions and instructions.strip()
        else READ_ALOUD_PROMPT
    )

    pcm_audio = bytearray()
    async with client.realtime.connect(model=tts_model) as connection:
        for chunk in chunks:
            await connection.response.create(
                response={
                    "conversation": "none",
                    "output_modalities": ["audio"],
                    "audio": {
                        "output": {
                            "voice": selected_voice,
                            "format": {"type": "audio/pcm", "rate": REALTIME_SAMPLE_RATE},
                        }
                    },
                    "instructions": combined_instructions,
                    "input": [
                        {
                            "type": "message",
                            "role": "user",
                            "content": [{"type": "input_text", "text": chunk}],
                        }
                    ],
                }
            )
            chunk_audio = bytearray()
            completed = False
            async for event in connection:
                if event.type == "response.output_audio.delta":
                    chunk_audio.extend(base64.b64decode(event.delta))
                elif event.type == "error":
                    raise RuntimeError(f"Speech generation failed: {event.error.message}")
                elif event.type == "response.done":
                    if event.response.status != "completed":
                        raise RuntimeError(
                            f"Speech generation ended as {event.response.status}"
                        )
                    completed = True
                    break
            if not completed:
                raise RuntimeError("Realtime connection closed before speech generation finished")
            if not chunk_audio:
                raise RuntimeError("Speech generation returned no audio")
            pcm_audio.extend(chunk_audio)

    return pcm16_to_wav(bytes(pcm_audio))

def init_session_state():
    defaults = {
        "initialized": False,
        "qdrant_url": "",
        "qdrant_api_key": "",
        "firecrawl_api_key": "",
        "openai_api_key": "",
        "doc_url": "",
        "setup_complete": False,
        "client": None,
        "embedding_model": None,
        "processor_agent": None,
        "tts_agent": None,
        "selected_voice": "coral"
    }
    
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value

def sidebar_config():
    with st.sidebar:
        st.title("🔑 Configuration")
        st.markdown("---")
        
        st.session_state.qdrant_url = st.text_input(
            "Qdrant URL",
            value=st.session_state.qdrant_url,
            type="password"
        )
        st.session_state.qdrant_api_key = st.text_input(
            "Qdrant API Key",
            value=st.session_state.qdrant_api_key,
            type="password"
        )
        st.session_state.firecrawl_api_key = st.text_input(
            "Firecrawl API Key",
            value=st.session_state.firecrawl_api_key,
            type="password"
        )
        st.session_state.openai_api_key = st.text_input(
            "OpenAI API Key",
            value=st.session_state.openai_api_key,
            type="password"
        )
        
        st.markdown("---")
        st.session_state.doc_url = st.text_input(
            "Documentation URL",
            value=st.session_state.doc_url,
            placeholder="https://docs.example.com"
        )
        
        st.markdown("---")
        st.markdown("### 🎤 Voice Settings")
        voices = REALTIME_VOICES
        current_voice = (
            st.session_state.selected_voice
            if st.session_state.selected_voice in voices
            else "coral"
        )
        st.session_state.selected_voice = st.selectbox(
            "Select Voice",
            options=voices,
            index=voices.index(current_voice),
            help="Choose the voice for the audio response"
        )
        
        connection = connection_fingerprint(
            st.session_state.qdrant_url, st.session_state.qdrant_api_key
        )
        if st.session_state.get("indexed_url") != st.session_state.doc_url:
            st.session_state.setup_complete = False
        if st.session_state.get("indexed_connection") not in (None, connection):
            # The saved client is signed in with the previous Qdrant settings.
            forget_indexed_documents()
        if st.button("Initialize System", type="primary"):
            st.session_state.setup_complete = False
            st.session_state.pop("saved_answer", None)
            collection = "docs_" + uuid.uuid4().hex
            if all([
                st.session_state.qdrant_url,
                st.session_state.qdrant_api_key,
                st.session_state.firecrawl_api_key,
                st.session_state.openai_api_key,
                st.session_state.doc_url
            ]):
                progress_placeholder = st.empty()
                with progress_placeholder.container():
                    try:
                        st.markdown("🔄 Setting up Qdrant connection...")
                        client, embedding_model = setup_qdrant_collection(
                            st.session_state.qdrant_url,
                            st.session_state.qdrant_api_key, collection
                        )
                        st.session_state.client = client
                        st.session_state.embedding_model = embedding_model
                        st.markdown("✅ Qdrant setup complete!")
                        
                        st.markdown("🔄 Crawling documentation pages...")
                        pages = crawl_documentation(
                            st.session_state.firecrawl_api_key,
                            st.session_state.doc_url
                        )
                        st.markdown(f"✅ Crawled {len(pages)} documentation pages!")
                        
                        if not any((page["content"] or "").strip() for page in pages):
                            raise ValueError("No documentation pages to index")
                        store_embeddings(
                            client,
                            embedding_model,
                            pages,
                            collection
                        )
                        
                        processor_agent, tts_agent = setup_agents()
                        st.session_state.processor_agent = processor_agent
                        st.session_state.tts_agent = tts_agent
                        
                        st.session_state.collection = collection
                        st.session_state.indexed_url = st.session_state.doc_url
                        st.session_state.indexed_connection = connection
                        st.session_state.setup_complete = True
                        st.success("✅ System initialized successfully!")
                        
                    except Exception as e:
                        st.error(f"Error during setup: {str(e)}")
            else:
                st.error("Please fill in all the required fields!")

def connection_fingerprint(*values: str) -> str:
    """Identify connection settings for change detection without copying the secrets."""
    digest = hashlib.sha256()
    for value in values:
        encoded = (value or "").encode("utf-8")
        digest.update(len(encoded).to_bytes(8, "big") + encoded)
    return digest.hexdigest()


def forget_indexed_documents():
    """Drop everything that depends on the Qdrant client of a previous connection."""
    st.session_state.setup_complete = False
    st.session_state.client = None
    st.session_state.embedding_model = None
    for key in ("collection", "indexed_url", "indexed_connection", "saved_answer"):
        st.session_state.pop(key, None)


def setup_qdrant_collection(qdrant_url: str, qdrant_api_key: str, collection_name: str = "docs_embeddings"):
    client = QdrantClient(url=qdrant_url, api_key=qdrant_api_key)
    embedding_model = TextEmbedding()
    test_embedding = list(embedding_model.embed(["test"]))[0]
    embedding_dim = len(test_embedding)
    
    try:
        client.create_collection(
            collection_name=collection_name,
            vectors_config=VectorParams(size=embedding_dim, distance=Distance.COSINE)
        )
    except Exception as e:
        if "already exists" not in str(e):
            raise e
    
    return client, embedding_model

def crawl_documentation(firecrawl_api_key: str, url: str, output_dir: Optional[str] = None):
    firecrawl = FirecrawlApp(api_key=firecrawl_api_key)
    pages = []
    
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)
    
    response = firecrawl.crawl_url(
        url,
        params={
            'limit': 5,
            'scrapeOptions': {
                'formats': ['markdown', 'html']
            }
        }
    )
    
    while True:
        for page in response.get('data', []):
            content = page.get('markdown') or page.get('html', '')
            metadata = page.get('metadata', {})
            source_url = metadata.get('sourceURL', '')
            
            if output_dir and content:
                filename = f"{uuid.uuid4()}.md"
                filepath = os.path.join(output_dir, filename)
                with open(filepath, 'w', encoding='utf-8') as f:
                    f.write(content)
            
            pages.append({
                "content": content,
                "url": source_url,
                "metadata": {
                    "title": metadata.get('title', ''),
                    "description": metadata.get('description', ''),
                    "language": metadata.get('language', 'en'),
                    "crawl_date": datetime.now().isoformat()
                }
            })
        
        next_url = response.get('next')
        if not next_url:
            break
            
        response = firecrawl.get(next_url)
        time.sleep(1)
    
    return pages

def store_embeddings(client: QdrantClient, embedding_model: TextEmbedding, pages: List[Dict], collection_name: str):
    for page in pages:
        content = page["content"]
        if not content or not content.strip():
            continue
        # Re-crawling a URL updates its document instead of adding another hit.
        # Pages without a source URL still need stable, distinct identities.
        identity = f"url:{page['url']}" if page["url"] else f"content:{content}"
        embedding = list(embedding_model.embed([content]))[0]
        client.upsert(
            collection_name=collection_name,
            points=[
                models.PointStruct(
                    id=str(uuid.uuid5(uuid.NAMESPACE_URL, identity)),
                    vector=embedding.tolist(),
                    payload={
                        "content": page["content"],
                        "url": page["url"],
                        **page["metadata"]
                    }
                )
            ]
        )

def setup_agents():
    # The agents carry no API key. Every session shares os.environ, so each run
    # gets its session's key through RunConfig in process_query instead.
    model_id = get_openai_model_id()

    processor_agent = Agent(
        name="Documentation Processor",
        instructions="""You are a helpful documentation assistant. Your task is to:
        1. Analyze the provided documentation content
        2. Answer the user's question clearly and concisely
        3. Include relevant examples when available
        4. Cite the source URLs when referencing specific content
        5. Keep responses natural and conversational
        6. Format your response in a way that's easy to speak out loud""",
        model=model_id
    )

    tts_agent = Agent(
        name="Text-to-Speech Agent",
        instructions="""You are a text-to-speech agent. Your task is to:
        1. Convert the processed documentation response into natural speech
        2. Maintain proper pacing and emphasis
        3. Handle technical terms clearly
        4. Keep the tone professional but friendly
        5. Use appropriate pauses for better comprehension
        6. Ensure the speech is clear and well-articulated""",
        model=model_id
    )
    
    return processor_agent, tts_agent

async def process_query(
    query: str,
    client: QdrantClient,
    embedding_model: TextEmbedding,
    processor_agent: Agent,
    tts_agent: Agent,
    collection_name: str,
    openai_api_key: str
):
    try:
        query_embedding = list(embedding_model.embed([query]))[0]
        search_response = client.query_points(
            collection_name=collection_name,
            query=query_embedding.tolist(),
            limit=3,
            with_payload=True
        )
        
        search_results = search_response.points if hasattr(search_response, 'points') else []
        
        if not search_results:
            raise Exception("No relevant documents found in the vector database")
        
        context = "Based on the following documentation:\n\n"
        for result in search_results:
            payload = result.payload
            if not payload:
                continue
            url = payload.get('url', 'Unknown URL')
            content = payload.get('content', '')
            context += f"From {url}:\n{content}\n\n"
        
        context += f"\nUser Question: {query}\n\n"
        context += "Please provide a clear, concise answer that can be easily spoken out loud."
        
        # Every session shares os.environ, so give each run its own key, traces included.
        run_config = RunConfig(
            model_provider=OpenAIProvider(api_key=openai_api_key),
            tracing={"api_key": openai_api_key},
        )
        processor_result = await Runner.run(processor_agent, context, run_config=run_config)
        processor_response = processor_result.final_output
        
        tts_result = await Runner.run(tts_agent, processor_response, run_config=run_config)
        tts_response = tts_result.final_output
        
        async with AsyncOpenAI(api_key=openai_api_key) as async_openai:
            audio_bytes = await synthesize_speech_realtime(
                async_openai,
                text=processor_response,
                voice=st.session_state.selected_voice,
                instructions=tts_response,
            )

        temp_dir = tempfile.gettempdir()
        audio_path = os.path.join(temp_dir, f"response_{uuid.uuid4()}.wav")

        with open(audio_path, "wb") as f:
            f.write(audio_bytes)
                
        return {
            "status": "success",
            "text_response": processor_response,
            "tts_instructions": tts_response,
            "audio_path": audio_path,
            "sources": [r.payload.get("url", "Unknown URL") for r in search_results if r.payload],
            "query_details": {
                "vector_size": len(query_embedding),
                "results_found": len(search_results),
                "collection_name": collection_name
            }
        }
    
    except Exception as e:
        return {
            "status": "error",
            "error": str(e),
            "query": query
        }

def run_streamlit():
    st.set_page_config(
        page_title="Customer Support Voice Agent",
        page_icon="🎙️",
        layout="wide"
    )
    
    init_session_state()
    sidebar_config()
    
    st.title("🎙️ Customer Support Voice Agent")
    st.markdown("""
    Get OpenAI SDK voice-powered answers to your documentation questions! Simply:
    1. Configure your API keys in the sidebar
    2. Enter the documentation URL you want to learn about or have questions about
    3. Ask your question below and get both text and voice responses
    """)
    
    query = st.text_input(
        "What would you like to know about the documentation?",
        placeholder="e.g., How do I authenticate API requests?",
        disabled=not st.session_state.setup_complete
    )
    
    if query and st.session_state.setup_complete:
        with st.status("Processing your query...", expanded=True) as status:
            try:
                st.markdown("🔄 Searching documentation and generating response...")
                key = (query, st.session_state.selected_voice, st.session_state.collection)
                saved = st.session_state.get("saved_answer")
                if saved and saved[0] == key:
                    result = saved[1]
                else:
                    result = asyncio.run(process_query(
                        query,
                        st.session_state.client,
                        st.session_state.embedding_model,
                        st.session_state.processor_agent,
                        st.session_state.tts_agent,
                        st.session_state.collection,
                        st.session_state.openai_api_key
                    ))
                
                    if result["status"] == "success":
                        st.session_state.saved_answer = (key, result)
                if result["status"] == "success":
                    status.update(label="✅ Query processed!", state="complete")
                    
                    st.markdown("### Response:")
                    st.write(result["text_response"])
                    
                    if "audio_path" in result:
                        st.markdown(f"### 🔊 Audio Response (Voice: {st.session_state.selected_voice})")
                        st.audio(result["audio_path"], format="audio/wav", start_time=0)
                        
                        with open(result["audio_path"], "rb") as audio_file:
                            audio_bytes = audio_file.read()
                            st.download_button(
                                label="📥 Download Audio Response",
                                data=audio_bytes,
                                file_name=f"voice_response_{st.session_state.selected_voice}.wav",
                                mime="audio/wav"
                            )
                    
                    st.markdown("### Sources:")
                    for source in result["sources"]:
                        st.markdown(f"- {source}")
                else:
                    status.update(label="❌ Error processing query", state="error")
                    st.error(f"Error: {result.get('error', 'Unknown error occurred')}")
                    
            except Exception as e:
                status.update(label="❌ Error processing query", state="error")
                st.error(f"Error processing query: {str(e)}")
    
    elif not st.session_state.setup_complete:
        st.info("👈 Please configure the system using the sidebar first!")

if __name__ == "__main__":
    run_streamlit()
