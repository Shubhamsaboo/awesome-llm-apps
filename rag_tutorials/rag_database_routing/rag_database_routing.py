from dataclasses import dataclass
import os
import tempfile
from typing import Any, Dict, List, Literal, Optional

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.run.base import RunStatus
from ddgs import DDGS
from langchain.chains.combine_documents import create_stuff_documents_chain
from langchain_community.document_loaders import PyPDFLoader
from langchain_community.vectorstores import Qdrant
from langchain_core.documents import Document
from langchain_core.language_models import BaseLanguageModel
from langchain_core.messages import HumanMessage
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langgraph.prebuilt import create_react_agent
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams
import streamlit as st

DEFAULT_OPENAI_MODEL = "gpt-6-luna"
DatabaseType = Literal["products", "support", "finance"]


def get_openai_model_id() -> str:
    """Return the configured OpenAI model ID from OPENAI_MODEL, or the default."""
    return (os.getenv("OPENAI_MODEL") or "").strip() or DEFAULT_OPENAI_MODEL


def build_chat_model(model_id: str, api_key: str, **extra_kwargs: Any) -> ChatOpenAI:
    """Build a ChatOpenAI client compatible with GPT-6 tool calling on Chat Completions."""
    kwargs: Dict[str, Any] = {
        "model": model_id,
        "api_key": api_key,
        "temperature": 0,
        **extra_kwargs,
    }
    if model_id.lower().startswith("gpt-6") and "reasoning_effort" not in kwargs:
        kwargs["reasoning_effort"] = "none"
    return ChatOpenAI(**kwargs)


def init_session_state():
    """Initialize session state variables."""
    defaults = {
        "openai_api_key": "",
        "qdrant_url": "",
        "qdrant_api_key": "",
        "embeddings": None,
        "llm": None,
        "databases": {},
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


init_session_state()


@dataclass
class CollectionConfig:
    name: str
    description: str
    collection_name: str


COLLECTIONS: Dict[DatabaseType, CollectionConfig] = {
    "products": CollectionConfig(
        name="Product Information",
        description="Product details, specifications, and features",
        collection_name="products_collection",
    ),
    "support": CollectionConfig(
        name="Customer Support & FAQ",
        description="Customer support information, frequently asked questions, and guides",
        collection_name="support_collection",
    ),
    "finance": CollectionConfig(
        name="Financial Information",
        description="Financial data, revenue, costs, and liabilities",
        collection_name="finance_collection",
    ),
}


def initialize_models() -> bool:
    """Initialize OpenAI models and Qdrant collections for the current session."""
    if not (
        st.session_state.openai_api_key
        and st.session_state.qdrant_url
        and st.session_state.qdrant_api_key
    ):
        return False

    key = st.session_state.openai_api_key
    st.session_state.embeddings = OpenAIEmbeddings(
        model="text-embedding-3-small",
        api_key=key,
    )
    st.session_state.llm = build_chat_model(get_openai_model_id(), key)

    try:
        client = QdrantClient(
            url=st.session_state.qdrant_url,
            api_key=st.session_state.qdrant_api_key,
        )
        client.get_collections()
        vector_size = 1536
        st.session_state.databases = {}
        for db_type, config in COLLECTIONS.items():
            try:
                client.get_collection(config.collection_name)
            except Exception:
                client.create_collection(
                    collection_name=config.collection_name,
                    vectors_config=VectorParams(size=vector_size, distance=Distance.COSINE),
                )

            st.session_state.databases[db_type] = Qdrant(
                client=client,
                collection_name=config.collection_name,
                embeddings=st.session_state.embeddings,
            )
        return True
    except Exception as e:
        st.error(f"Failed to connect to Qdrant: {e}")
        return False


def process_document(file) -> List[Document]:
    """Extract and chunk text from an uploaded PDF."""
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp_file:
            tmp_file.write(file.getvalue())
            tmp_path = tmp_file.name

        documents = PyPDFLoader(tmp_path).load()
        splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200)
        return splitter.split_documents(documents)
    except Exception as e:
        st.error(f"Error processing document: {e}")
        return []
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)


def create_routing_agent() -> Agent:
    """Create the Agno query-routing agent using OpenAI Responses."""
    return Agent(
        model=OpenAIResponses(
            id=get_openai_model_id(),
            api_key=st.session_state.openai_api_key,
        ),
        tools=[],
        description=(
            "You are a query routing expert. Analyze the user's question and choose "
            "exactly one database: 'products', 'support', or 'finance'. "
            "If none fits, return 'none' or an empty response."
        ),
        instructions=[
            "Follow these rules strictly:",
            "1. For products, features, specifications, or product manuals -> return 'products'",
            "2. For help, troubleshooting, customer service, FAQs, or guides -> return 'support'",
            "3. For costs, revenue, pricing, financial data, or reports -> return 'finance'",
            "4. Return ONLY the database name, with no extra text or explanation",
            "5. If you are not confident about the routing, return 'none' or an empty response",
        ],
        markdown=False,
    )


def route_query(question: str) -> Optional[DatabaseType]:
    """Route a question via vector similarity first, then LLM routing.

    Returns None only when the router determines no database matches.
    Raises RuntimeError on database or model errors so failures do not leak to web search.
    """
    try:
        best_score = -1.0
        best_db_type: Optional[DatabaseType] = None

        for db_type, db in st.session_state.databases.items():
            results = db.similarity_search_with_score(question, k=3)
            if results:
                avg_score = sum(score for _, score in results) / len(results)
                if avg_score > best_score:
                    best_score = avg_score
                    best_db_type = db_type

        confidence_threshold = 0.5
        if best_score >= confidence_threshold and best_db_type:
            st.success(
                f"Using vector similarity routing: {best_db_type} (confidence: {best_score:.3f})"
            )
            return best_db_type

        st.warning(
            f"Low confidence scores (below {confidence_threshold}), falling back to LLM routing"
        )

        routing_agent = create_routing_agent()
        response = routing_agent.run(question)
        run_status = getattr(response, "status", None)
        if run_status is not None and run_status != RunStatus.completed:
            detail = (
                response.content.strip()
                if isinstance(getattr(response, "content", None), str)
                else ""
            )
            raise RuntimeError(f"Routing failed: {detail or run_status}")

        raw_content = getattr(response, "content", None)
        if not isinstance(raw_content, str):
            raise RuntimeError("Routing failed: router returned no text content.")

        stripped = raw_content.strip()
        if stripped == "":
            st.warning("No suitable database found, will use web search fallback")
            return None

        cleaned = stripped
        if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in ("'", '"', "`"):
            cleaned = cleaned[1:-1].strip()
        db_type = cleaned.lower()

        if db_type in COLLECTIONS:
            st.success(f"Using LLM routing decision: {db_type}")
            return db_type
        if db_type == "none":
            st.warning("No suitable database found, will use web search fallback")
            return None

        raise RuntimeError(f"Routing failed: unexpected routing decision {raw_content!r}")
    except RuntimeError:
        raise
    except Exception as e:
        raise RuntimeError("Routing failed. Check the database and model connections.") from e


def create_fallback_agent(chat_model: BaseLanguageModel):
    """Create a LangGraph ReAct agent backed by DuckDuckGo web search."""

    def web_research(query: str) -> str:
        """Search the web and return formatted snippets."""
        try:
            results = DDGS().text(query, backend="duckduckgo", max_results=5)
            lines = [
                f"{item.get('title', 'Untitled')} ({item.get('href', '')}): {item.get('body', '')}"
                for item in results
            ]
            return "\n".join(lines) if lines else "No web results found."
        except Exception as e:
            return f"Search failed: {e}. Providing answer based on general knowledge."

    return create_react_agent(model=chat_model, tools=[web_research], debug=False)


def query_database(db: Qdrant, question: str) -> tuple[str, list]:
    """Retrieve matching chunks from a Qdrant collection and answer the question."""
    try:
        retriever = db.as_retriever(search_type="similarity", search_kwargs={"k": 4})
        relevant_docs = retriever.invoke(question)
        if not relevant_docs:
            raise ValueError("No relevant documents found in database")

        retrieval_qa_prompt = ChatPromptTemplate.from_messages([
            (
                "system",
                "You are a helpful AI assistant that answers questions based on provided context. "
                "Be direct and concise. If the context is insufficient, state that clearly.",
            ),
            ("human", "Here is the context:\n{context}"),
            ("human", "Question: {input}"),
        ])
        combine_docs_chain = create_stuff_documents_chain(st.session_state.llm, retrieval_qa_prompt)
        answer = combine_docs_chain.invoke({"input": question, "context": relevant_docs})
        return answer, relevant_docs
    except Exception as e:
        st.error(f"Error: {e}")
        return "I encountered an error. Please try rephrasing your question.", []


def _handle_web_fallback(question: str) -> tuple[str, list]:
    st.info("No relevant documents found. Searching web...")
    fallback_agent = create_fallback_agent(st.session_state.llm)

    with st.spinner("Researching..."):
        agent_input = {
            "messages": [
                HumanMessage(content=f"Research and provide a detailed answer for: '{question}'")
            ],
            "is_last_step": False,
        }
        try:
            response = fallback_agent.invoke(agent_input, config={"recursion_limit": 100})
            if isinstance(response, dict) and response.get("messages"):
                answer = response["messages"][-1].content
                if answer:
                    return f"Web Search Result:\n{answer}", []
            raise ValueError("Empty web fallback answer")
        except Exception:
            fallback_response = st.session_state.llm.invoke(question).content
            return f"Web search unavailable. General response: {fallback_response}", []


def main():
    """Main Streamlit application."""
    st.set_page_config(page_title="RAG Agent with Database Routing", page_icon="📚")
    st.title("📠 RAG Agent with Database Routing")

    with st.sidebar:
        st.header("Configuration")
        api_key = st.text_input(
            "Enter OpenAI API Key:",
            type="password",
            value=st.session_state.openai_api_key,
            key="api_key_input",
        )
        qdrant_url = st.text_input(
            "Enter Qdrant URL:",
            value=st.session_state.qdrant_url,
            help="Example: https://your-cluster.qdrant.tech",
        )
        qdrant_api_key = st.text_input(
            "Enter Qdrant API Key:",
            type="password",
            value=st.session_state.qdrant_api_key,
        )

        st.session_state.openai_api_key = api_key.strip()
        st.session_state.qdrant_url = qdrant_url.strip()
        st.session_state.qdrant_api_key = qdrant_api_key.strip()

        if (
            st.session_state.openai_api_key
            and st.session_state.qdrant_url
            and st.session_state.qdrant_api_key
        ):
            if initialize_models():
                st.success("Connected to OpenAI and Qdrant successfully!")
            else:
                st.error("Failed to initialize. Please check your credentials.")
                st.stop()
        else:
            st.warning("Please enter all required credentials to continue")
            st.stop()

        st.markdown("---")

    st.header("Document Upload")
    st.info("Upload PDFs into one or more specialized databases.")
    tabs = st.tabs([cfg.name for cfg in COLLECTIONS.values()])

    for (collection_type, collection_config), tab in zip(COLLECTIONS.items(), tabs):
        with tab:
            st.write(collection_config.description)
            uploaded_files = st.file_uploader(
                f"Upload PDF documents to {collection_config.name}",
                type="pdf",
                key=f"upload_{collection_type}",
                accept_multiple_files=True,
            )
            if uploaded_files:
                with st.spinner("Processing documents..."):
                    all_texts = []
                    for uploaded_file in uploaded_files:
                        all_texts.extend(process_document(uploaded_file))
                    if all_texts:
                        st.session_state.databases[collection_type].add_documents(all_texts)
                        st.success("Documents processed and added to the database!")

    st.header("Ask Questions")
    question = st.text_input("Enter your question:")

    if question:
        with st.spinner("Finding answer..."):
            try:
                collection_type = route_query(question)
            except RuntimeError as error:
                st.error(str(error))
                return

            if collection_type is None:
                answer, _ = _handle_web_fallback(question)
                st.write("### Answer (from web search)")
                st.write(answer)
            else:
                st.info(f"Routing question to: {COLLECTIONS[collection_type].name}")
                answer, _ = query_database(st.session_state.databases[collection_type], question)
                st.write("### Answer")
                st.write(answer)


if __name__ == "__main__":
    main()
