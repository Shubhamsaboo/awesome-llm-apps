from dataclasses import dataclass
import hashlib
import os
import tempfile
from typing import Any, Dict, List, Literal, Optional
import uuid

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
        # Unguessable per-session collection suffix, one for each Qdrant destination.
        "collection_namespaces": {},
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


init_session_state()


@dataclass
class CollectionConfig:
    name: str
    description: str
    collection_name: str  # Prefix of each session's own Qdrant collection name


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


VECTOR_SIZE = 1536


def connection_fingerprint(*values: str) -> str:
    """Identify connection settings for change detection without copying the secrets."""
    digest = hashlib.sha256()
    for value in values:
        encoded = (value or "").encode("utf-8")
        digest.update(len(encoded).to_bytes(8, "big") + encoded)
    return digest.hexdigest()


def qdrant_destination() -> str:
    """Fingerprint of the Qdrant cluster and key the session currently points at."""
    return connection_fingerprint(st.session_state.qdrant_url, st.session_state.qdrant_api_key)


def session_namespace() -> str:
    """This session's random collection suffix on the current Qdrant destination.

    Each destination keeps its own suffix, so after switching clusters and back
    the session still finds, and can still delete, what it stored on the first.
    """
    return st.session_state.collection_namespaces.setdefault(
        qdrant_destination(), uuid.uuid4().hex
    )


def session_collection_name(db_type: DatabaseType) -> str:
    """Qdrant collection that holds this browser session's documents for one database.

    Sessions often share one Qdrant cluster. Each session reads and writes only
    collections carrying its own random namespace, so one session's uploads are
    never retrieved for another session's questions.
    """
    return f"{COLLECTIONS[db_type].collection_name}_{session_namespace()}"


def forget_connection() -> None:
    """Drop everything built with a previous or incomplete set of credentials."""
    st.session_state.embeddings = None
    st.session_state.llm = None
    st.session_state.qdrant_client = None
    st.session_state.databases = {}


def apply_credentials(openai_api_key: str, qdrant_url: str, qdrant_api_key: str) -> None:
    """Store what the sidebar inputs hold now, including inputs that were cleared."""
    st.session_state.openai_api_key = (openai_api_key or "").strip()
    st.session_state.qdrant_url = (qdrant_url or "").strip()
    st.session_state.qdrant_api_key = (qdrant_api_key or "").strip()
    destination = qdrant_destination()
    if st.session_state.get("active_destination") != destination:
        forget_connection()
        st.session_state.active_destination = destination
        # New upload and question widgets: files chosen and questions asked for
        # the previous destination must not be used with this one.
        st.session_state.upload_generation = st.session_state.get("upload_generation", 0) + 1


def _open_database(client: QdrantClient, db_type: DatabaseType) -> Qdrant:
    return Qdrant(
        client=client,
        collection_name=session_collection_name(db_type),
        embeddings=st.session_state.embeddings,
    )


def initialize_models() -> bool:
    """Initialize OpenAI models and reopen this session's Qdrant collections."""
    forget_connection()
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
        # Test the connection, and reopen the collections this session already filled.
        # A collection left empty by a failed upload is not a database to route to.
        existing = {collection.name for collection in client.get_collections().collections}
        databases = {}
        for db_type in COLLECTIONS:
            name = session_collection_name(db_type)
            if name in existing and client.count(collection_name=name, exact=True).count > 0:
                databases[db_type] = _open_database(client, db_type)
        st.session_state.qdrant_client = client
        st.session_state.databases = databases
        return True
    except Exception as e:
        forget_connection()
        st.error(f"Failed to connect to Qdrant: {e}")
        return False


def add_session_documents(db_type: DatabaseType, documents: List[Document], ids: List[str]) -> None:
    """Store documents in this session's collection for one database.

    The database becomes available for routing only after the documents are
    stored. A collection created for an upload that then fails is removed again.
    """
    client = st.session_state.qdrant_client
    name = session_collection_name(db_type)
    created = not client.collection_exists(name)
    if created:
        client.create_collection(
            collection_name=name,
            vectors_config=VectorParams(size=VECTOR_SIZE, distance=Distance.COSINE),
        )
    try:
        db = _open_database(client, db_type)
        db.add_documents(documents, ids=ids)
    except Exception:
        if created:
            try:
                client.delete_collection(name)
            except Exception as cleanup_error:
                st.warning(f"Could not remove the empty collection {name}: {cleanup_error}")
        raise
    st.session_state.databases[db_type] = db


def delete_session_documents() -> None:
    """Delete this session's collections on the current Qdrant destination."""
    client = st.session_state.qdrant_client
    for db_type in COLLECTIONS:
        name = session_collection_name(db_type)
        if client.collection_exists(name):
            client.delete_collection(name)
    st.session_state.databases = {}
    destination = qdrant_destination()
    st.session_state.stored_uploads = {
        key for key in st.session_state.get("stored_uploads", set()) if key[0] != destination
    }
    # A new namespace and new upload and question widgets, so nothing is
    # re-added and the last question is not asked again.
    st.session_state.collection_namespaces[destination] = uuid.uuid4().hex
    st.session_state.upload_generation = st.session_state.get("upload_generation", 0) + 1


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


class NoDocumentsError(RuntimeError):
    """The router chose a database this session has stored no documents in."""

    def __init__(self, db_type: DatabaseType):
        self.db_type = db_type
        super().__init__(
            f"This question belongs to {COLLECTIONS[db_type].name}, which has no documents "
            "in this session. Upload documents to that database and ask again."
        )


def route_query(question: str) -> Optional[DatabaseType]:
    """Route a question via vector similarity first, then LLM routing.

    Returns None only when the router determines no database matches.
    Raises RuntimeError on database or model errors, and NoDocumentsError when
    the router picks a database without documents, so neither reaches web search.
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
            # Only route to a database this session has uploaded documents to.
            if db_type in st.session_state.databases:
                st.success(f"Using LLM routing decision: {db_type}")
                return db_type
            # The question is about the user's own data, so it is not sent to web search.
            raise NoDocumentsError(db_type)
        if db_type == "none":
            st.warning("No suitable database found, will use web search fallback")
            return None

        raise RuntimeError(f"Routing failed: unexpected routing decision {raw_content!r}")
    except RuntimeError:
        raise
    except Exception as e:
        raise RuntimeError("Routing failed. Check the database and model connections.") from e


def search_web(query: str, max_results: int = 5) -> List[Dict[str, Any]]:
    """Search the web with the ddgs package listed in requirements.txt.

    Returns result dictionaries with "title", "href" and "body". Raises when the
    search cannot run or finds nothing.
    """
    return DDGS().text(query, backend="duckduckgo", max_results=max_results)


def format_search_results(results: List[Dict[str, Any]]) -> str:
    entries = []
    for result in results:
        parts = [str(result.get(field) or "").strip() for field in ("title", "href", "body")]
        if any(parts):
            entries.append("\n".join(part for part in parts if part))
    return "\n\n".join(entries)


def create_fallback_agent(chat_model: BaseLanguageModel, searches: Optional[List[bool]] = None):
    """Create a LangGraph agent for web research.

    ``searches`` receives one entry per search the agent runs: True when it
    returned web results, False when it failed or found nothing.
    """
    searches = searches if searches is not None else []

    def web_research(query: str) -> str:
        """Search the web and return the top results."""
        try:
            results = format_search_results(search_web(query))
        except Exception as e:
            searches.append(False)
            return f"Web search is unavailable ({e}). No web results were retrieved."
        searches.append(bool(results))
        return results or "The web search returned no results."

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


WEB_ANSWER_LABEL = "Web Search Result:"
GENERAL_ANSWER_LABEL = "Web search unavailable. General model response (not based on web results):"


def _handle_web_fallback(question: str) -> tuple[str, list]:
    st.info("No relevant documents found. Searching web...")
    searches: List[bool] = []
    fallback_agent = create_fallback_agent(st.session_state.llm, searches)

    with st.spinner("Researching..."):
        agent_input = {
            "messages": [
                HumanMessage(content=f"Research and provide a detailed answer for: '{question}'")
            ],
            "is_last_step": False,
        }

        answer = None
        try:
            response = fallback_agent.invoke(agent_input, config={"recursion_limit": 100})
            if isinstance(response, dict) and response.get("messages"):
                answer = response["messages"][-1].content
        except Exception:
            answer = None

        # Only an answer written after a search that returned results is web research.
        if answer and any(searches):
            return f"{WEB_ANSWER_LABEL}\n{answer}", []

        st.warning("Web search was unavailable, so this answer is not based on web results.")
        if not answer:
            answer = st.session_state.llm.invoke(question).content
        return f"{GENERAL_ANSWER_LABEL}\n{answer}", []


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

        # A cleared input clears the stored credential too.
        apply_credentials(api_key, qdrant_url, qdrant_api_key)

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
            forget_connection()
            st.warning("Please enter all required credentials to continue")
            st.stop()

        st.markdown("---")
        st.caption(
            "Uploaded documents are stored in Qdrant collections that belong to this browser session only. "
            "After switching to another Qdrant cluster, switch back to delete what was stored on this one."
        )
        if st.button("Delete this session's documents"):
            try:
                delete_session_documents()
                st.success("This session's documents were deleted.")
            except Exception as e:
                st.error(f"Could not delete this session's documents: {e}")

    st.header("Document Upload")
    st.info("Upload PDFs into one or more specialized databases.")
    tabs = st.tabs([cfg.name for cfg in COLLECTIONS.values()])

    for (collection_type, collection_config), tab in zip(COLLECTIONS.items(), tabs):
        with tab:
            st.write(collection_config.description)
            uploaded_files = st.file_uploader(
                f"Upload PDF documents to {collection_config.name}",
                type="pdf",
                key=f"upload_{collection_type}_{session_namespace()}_{st.session_state.upload_generation}",
                accept_multiple_files=True,
            )
            if uploaded_files:
                with st.spinner("Processing documents..."):
                    seen = st.session_state.setdefault("stored_uploads", set())
                    batch = set()
                    all_texts = []
                    ids = []
                    for uploaded_file in uploaded_files:
                        content_hash = hashlib.sha256(uploaded_file.getvalue()).hexdigest()
                        key = (qdrant_destination(), session_collection_name(collection_type), content_hash)
                        if key in seen or key in batch:
                            continue
                        texts = process_document(uploaded_file)
                        if texts:
                            batch.add(key)
                            all_texts.extend(texts)
                            # Stable ids: retrying a partly stored file overwrites its chunks.
                            ids.extend(
                                str(uuid.uuid5(uuid.NAMESPACE_OID, f"{content_hash}:{index}"))
                                for index in range(len(texts))
                            )

                    if all_texts:
                        try:
                            add_session_documents(collection_type, all_texts, ids)
                        except Exception as e:
                            st.error(f"Could not store the documents: {e}. Upload them again to retry.")
                        else:
                            seen.update(batch)
                            st.success("Documents processed and added to the database!")

    st.header("Ask Questions")
    # A question is processed only in the run where it is submitted, never in a
    # rerun caused by another widget such as an upload or the delete button. The
    # keys change with the Qdrant destination and after a delete, which empties
    # the question box so an earlier question is not asked again by mistake.
    generation = st.session_state.upload_generation
    with st.form(f"question_form_{generation}"):
        question = st.text_input("Enter your question:", key=f"question_{generation}")
        submitted = st.form_submit_button("Ask")
    question = (question or "").strip()

    if submitted and question:
        with st.spinner("Finding answer..."):
            try:
                collection_type = route_query(question)
            except NoDocumentsError as error:
                st.warning(str(error))
                return
            except RuntimeError as error:
                st.error(str(error))
                return

            if collection_type is None:
                answer, _ = _handle_web_fallback(question)
                st.write("### Answer (no matching documents)")
                st.write(answer)
            else:
                st.info(f"Routing question to: {COLLECTIONS[collection_type].name}")
                answer, _ = query_database(st.session_state.databases[collection_type], question)
                st.write("### Answer")
                st.write(answer)


if __name__ == "__main__":
    main()
