import os
import hashlib
import uuid
from typing import List, Dict, Any, Literal, Optional
from dataclasses import dataclass
import streamlit as st
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.document_loaders import PyPDFLoader
from langchain_community.vectorstores import Qdrant
from langchain_openai import OpenAIEmbeddings
from langchain_openai import ChatOpenAI
import tempfile
from agno.agent import Agent
from agno.models.openai import OpenAIChat
from langchain_core.messages import HumanMessage
from langchain.chains.combine_documents import create_stuff_documents_chain
from langchain import hub
from langgraph.prebuilt import create_react_agent
from ddgs import DDGS
from langchain_core.language_models import BaseLanguageModel
from langchain_core.prompts import ChatPromptTemplate
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams

def init_session_state():
    """Initialize session state variables"""
    if 'openai_api_key' not in st.session_state:
        st.session_state.openai_api_key = ""
    if 'qdrant_url' not in st.session_state:
        st.session_state.qdrant_url = ""
    if 'qdrant_api_key' not in st.session_state:
        st.session_state.qdrant_api_key = ""
    if 'embeddings' not in st.session_state:
        st.session_state.embeddings = None
    if 'llm' not in st.session_state:
        st.session_state.llm = None
    if 'databases' not in st.session_state:
        st.session_state.databases = {}
    if 'collection_namespaces' not in st.session_state:
        # Unguessable per-session collection suffix, one for each Qdrant destination.
        st.session_state.collection_namespaces = {}

init_session_state()

DatabaseType = Literal["products", "support", "finance"]
PERSIST_DIRECTORY = "db_storage"

@dataclass
class CollectionConfig:
    name: str
    description: str
    collection_name: str  # Prefix of each session's own Qdrant collection name

# Collection configurations
COLLECTIONS: Dict[DatabaseType, CollectionConfig] = {
    "products": CollectionConfig(
        name="Product Information",
        description="Product details, specifications, and features",
        collection_name="products_collection"
    ),
    "support": CollectionConfig(
        name="Customer Support & FAQ",
        description="Customer support information, frequently asked questions, and guides",
        collection_name="support_collection"
    ),
    "finance": CollectionConfig(
        name="Financial Information",
        description="Financial data, revenue, costs, and liabilities",
        collection_name="finance_collection"
    )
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
        # New upload widgets: files chosen for the previous destination must not
        # be indexed into this one.
        st.session_state.upload_generation = st.session_state.get("upload_generation", 0) + 1


def _open_database(client: QdrantClient, db_type: DatabaseType) -> Qdrant:
    return Qdrant(
        client=client,
        collection_name=session_collection_name(db_type),
        embeddings=st.session_state.embeddings,
    )


def initialize_models():
    """Initialize OpenAI models and Qdrant client"""
    forget_connection()
    if (st.session_state.openai_api_key and 
        st.session_state.qdrant_url and 
        st.session_state.qdrant_api_key):
        
        key = st.session_state.openai_api_key
        st.session_state.embeddings = OpenAIEmbeddings(model="text-embedding-3-small", api_key=key)
        st.session_state.llm = ChatOpenAI(temperature=0, api_key=key)
        
        try:
            client = QdrantClient(
                url=st.session_state.qdrant_url,
                api_key=st.session_state.qdrant_api_key
            )
            
            # Test connection, and reopen the collections this session already filled.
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
            st.error(f"Failed to connect to Qdrant: {str(e)}")
            return False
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
    db = _open_database(client, db_type)
    try:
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
    # A new namespace and new upload widgets, so nothing is re-added.
    st.session_state.collection_namespaces[destination] = uuid.uuid4().hex
    st.session_state.upload_generation = st.session_state.get("upload_generation", 0) + 1


def process_document(file) -> List[Document]:
    """Process uploaded PDF document"""
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix='.pdf') as tmp_file:
            tmp_file.write(file.getvalue())
            tmp_path = tmp_file.name
            
        loader = PyPDFLoader(tmp_path)
        documents = loader.load()
        
        # Clean up temporary file
        os.unlink(tmp_path)
        
        text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=1000,
            chunk_overlap=200
        )
        texts = text_splitter.split_documents(documents)
        
        return texts
    except Exception as e:
        st.error(f"Error processing document: {e}")
        return []

def create_routing_agent() -> Agent:
    """Creates a routing agent using agno framework"""
    return Agent(
        model=OpenAIChat(
            id="gpt-4o",
            api_key=st.session_state.openai_api_key
        ),
        tools=[],
        description="""You are a query routing expert. Your only job is to analyze questions and determine which database they should be routed to.
        You must respond with exactly one of these three options: 'products', 'support', or 'finance'. The user's question is: {question}""",
        instructions=[
            "Follow these rules strictly:",
            "1. For questions about products, features, specifications, or item details, or product manuals → return 'products'",
            "2. For questions about help, guidance, troubleshooting, or customer service, FAQ, or guides → return 'support'",
            "3. For questions about costs, revenue, pricing, or financial data, or financial reports and investments → return 'finance'",
            "4. Return ONLY the database name, no other text or explanation",
            "5. If you're not confident about the routing, return an empty response"
        ],
        markdown=False
    )

def route_query(question: str) -> Optional[DatabaseType]:
    """Route query by searching all databases and comparing relevance scores.
    Returns None if no suitable database is found."""
    try:
        best_score = -1
        best_db_type = None
        all_scores = {}  # Store all scores for debugging
        
        # Search each database and compare relevance scores
        for db_type, db in st.session_state.databases.items():
            results = db.similarity_search_with_score(
                question,
                k=3
            )
            
            if results:
                avg_score = sum(score for _, score in results) / len(results)
                all_scores[db_type] = avg_score
                
                if avg_score > best_score:
                    best_score = avg_score
                    best_db_type = db_type
        
        confidence_threshold = 0.5
        if best_score >= confidence_threshold and best_db_type:
            st.success(f"Using vector similarity routing: {best_db_type} (confidence: {best_score:.3f})")
            return best_db_type
            
        st.warning(f"Low confidence scores (below {confidence_threshold}), falling back to LLM routing")
        
        # Fallback to LLM routing
        routing_agent = create_routing_agent()
        response = routing_agent.run(question)
        
        db_type = (response.content
                  .strip()
                  .lower()
                  .translate(str.maketrans('', '', '`\'"')))
        
        # Only route to a database this session has uploaded documents to.
        if db_type in COLLECTIONS and db_type in st.session_state.databases:
            st.success(f"Using LLM routing decision: {db_type}")
            return db_type
            
        st.warning("No suitable database found, will use web search fallback")
        return None
        
    except Exception as e:
        st.error(f"Routing error: {str(e)}")
        return None

def search_web(query: str, max_results: int = 5) -> List[Dict[str, Any]]:
    """Search the web with the ddgs package listed in requirements.txt.

    Returns result dictionaries with "title", "href" and "body". Raises when the
    search cannot run or finds nothing.
    """
    return DDGS().text(query, max_results=max_results)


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
            return f"Web search is unavailable ({str(e)}). No web results were retrieved."
        searches.append(bool(results))
        return results or "The web search returned no results."

    tools = [web_research]
    
    agent = create_react_agent(model=chat_model,
                             tools=tools,
                             debug=False)
    
    return agent

def query_database(db: Qdrant, question: str) -> tuple[str, list]:
    """Query the database and return answer and relevant documents"""
    try:
        retriever = db.as_retriever(
            search_type="similarity",
            search_kwargs={"k": 4}
        )

        relevant_docs = retriever.get_relevant_documents(question)

        if relevant_docs:
            # Use simpler chain creation with hub prompt
            retrieval_qa_prompt = ChatPromptTemplate.from_messages([
                ("system", """You are a helpful AI assistant that answers questions based on provided context.
                             Always be direct and concise in your responses.
                             If the context doesn't contain enough information to fully answer the question, acknowledge this limitation.
                             Base your answers strictly on the provided context and avoid making assumptions."""),
                ("human", "Here is the context:\n{context}"),
                ("human", "Question: {input}"),
                ("assistant", "I'll help answer your question based on the context provided."),
                ("human", "Please provide your answer:"),
            ])
            combine_docs_chain = create_stuff_documents_chain(st.session_state.llm, retrieval_qa_prompt)
            answer = combine_docs_chain.invoke({
                "input": question,
                "context": relevant_docs,
            })
            return answer, relevant_docs
        
        raise ValueError("No relevant documents found in database")

    except Exception as e:
        st.error(f"Error: {str(e)}")
        return "I encountered an error. Please try rephrasing your question.", []
    
WEB_ANSWER_LABEL = "Web Search Result:"
GENERAL_ANSWER_LABEL = "Web search unavailable. General model response (not based on web results):"


def _handle_web_fallback(question: str) -> tuple[str, list]:
    st.info("No relevant documents found. Searching web...")
    searches: List[bool] = []
    fallback_agent = create_fallback_agent(st.session_state.llm, searches)
    
    with st.spinner('Researching...'):
        agent_input = {
            "messages": [
                HumanMessage(content=f"Research and provide a detailed answer for: '{question}'")
            ],
            "is_last_step": False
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
    """Main application function."""
    st.set_page_config(page_title="RAG Agent with Database Routing", page_icon="📚")
    st.title("📠 RAG Agent with Database Routing")
    
    # Sidebar for API keys and configuration
    with st.sidebar:
        st.header("Configuration")
        
        # OpenAI API Key
        api_key = st.text_input(
            "Enter OpenAI API Key:",
            type="password",
            value=st.session_state.openai_api_key,
            key="api_key_input"
        )
        
        # Qdrant Configuration
        qdrant_url = st.text_input(
            "Enter Qdrant URL:",
            value=st.session_state.qdrant_url,
            help="Example: https://your-cluster.qdrant.tech"
        )
        
        qdrant_api_key = st.text_input(
            "Enter Qdrant API Key:",
            type="password",
            value=st.session_state.qdrant_api_key
        )
        
        # Update session state. A cleared input clears the stored credential too.
        apply_credentials(api_key, qdrant_url, qdrant_api_key)
            
        # Initialize models if all credentials are provided
        if (st.session_state.openai_api_key and 
            st.session_state.qdrant_url and 
            st.session_state.qdrant_api_key):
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
        st.caption("Uploaded documents are stored in Qdrant collections that belong to this browser session only. "
                   "After switching to another Qdrant cluster, switch back to delete what was stored on this one.")
        if st.button("Delete this session's documents"):
            try:
                delete_session_documents()
                st.success("This session's documents were deleted.")
            except Exception as e:
                st.error(f"Could not delete this session's documents: {str(e)}")

    st.header("Document Upload")
    st.info("Upload documents to populate the databases. Each tab corresponds to a different database.")
    tabs = st.tabs([collection_config.name for collection_config in COLLECTIONS.values()])
    
    for (collection_type, collection_config), tab in zip(COLLECTIONS.items(), tabs):
        with tab:
            st.write(collection_config.description)
            uploaded_files = st.file_uploader(
                f"Upload PDF documents to {collection_config.name}",
                type="pdf",
                key=f"upload_{collection_type}_{session_namespace()}_{st.session_state.upload_generation}",
                accept_multiple_files=True  
            )
            
            if uploaded_files:
                with st.spinner('Processing documents...'):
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
                            ids.extend(str(uuid.uuid5(uuid.NAMESPACE_OID, f"{content_hash}:{index}"))
                                       for index in range(len(texts)))
                    
                    if all_texts:
                        try:
                            add_session_documents(collection_type, all_texts, ids)
                        except Exception as e:
                            st.error(f"Could not store the documents: {str(e)}. Upload them again to retry.")
                        else:
                            seen.update(batch)
                            st.success("Documents processed and added to the database!")
    
    # Query section
    st.header("Ask Questions")
    st.info("Enter your question below to find answers from the relevant database.")
    question = st.text_input("Enter your question:")
    
    if question:
        with st.spinner('Finding answer...'):
            # Route the question
            collection_type = route_query(question)
            
            if collection_type is None:
                # Use web search fallback directly
                answer, relevant_docs = _handle_web_fallback(question)
                st.write("### Answer (no matching documents)")
                st.write(answer)
            else:
                # Display routing information and query the database
                st.info(f"Routing question to: {COLLECTIONS[collection_type].name}")
                db = st.session_state.databases[collection_type]
                answer, relevant_docs = query_database(db, question)
                st.write("### Answer")
                st.write(answer)

if __name__ == "__main__":
    main()
