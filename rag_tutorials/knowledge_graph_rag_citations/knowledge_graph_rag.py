"""
Knowledge Graph RAG with Verifiable Citations

A Streamlit app demonstrating how Knowledge Graph-based RAG provides:
1. Multi-hop reasoning across documents
2. Source references linked to retrieved passages
3. Transparent reasoning traces

This example uses Ollama for local LLM inference and Neo4j for the knowledge graph.
"""

import streamlit as st
import ollama
from ollama import Client as OllamaClient
from neo4j import GraphDatabase
from typing import List, Dict, Set, Tuple
import re
import os
from dataclasses import dataclass, field
import json
import hashlib

# Configure Ollama host from environment (for Docker)
OLLAMA_HOST = os.environ.get('OLLAMA_HOST', 'http://localhost:11434')
ollama_client = OllamaClient(host=OLLAMA_HOST)


# ============================================================================
# Data Models
# ============================================================================

@dataclass
class Entity:
    """Represents an entity extracted from documents."""
    id: str
    name: str
    entity_type: str
    description: str
    source_doc: str
    source_chunk: str


@dataclass
class Relationship:
    """Represents a relationship between entities."""
    source: str
    target: str
    relation_type: str
    description: str
    source_doc: str


@dataclass
class Citation:
    """A source referenced by its original label in the model's answer."""
    source_id: str
    source_document: str
    source_text: str
    reasoning_path: List[str]


@dataclass
class AnswerWithCitations:
    """The model's answer and the results of looking up its references."""
    answer: str
    citations: List[Citation]
    reasoning_trace: List[str]
    unknown_references: List[str] = field(default_factory=list)


# ============================================================================
# Knowledge Graph Manager
# ============================================================================

def _entity_id(name: str, source_doc: str) -> str:
    """Use the same document-scoped identity for nodes and relationship endpoints."""
    return hashlib.md5(f"{name}_{source_doc}".encode()).hexdigest()[:12]


# Words that say little about the topic of a question.
_STOP_WORDS = frozenset("""
    about all an and any are as at be been but by can could did do does for from had has have how if in
    into is it its me my no not of on or our should so that the their them then there these they this
    those to us was we were what when where which who whom whose why will with would you your
""".split())


def _is_named(name: str, query: str) -> bool:
    """Whether the question contains the name or its plural as whole words."""
    # Capitals tell names such as WHO and CAN apart from "who" and "can".
    flags = 0 if name.lower() in _STOP_WORDS else re.IGNORECASE
    return bool(name and re.search(rf"(?<!\w){re.escape(name)}s?(?!\w)", query, flags))


def _terms(query: str) -> List[str]:
    return re.findall(r"[A-Za-z0-9]{3,}", query) or [query]


def _words(query: str) -> Set[str]:
    """The words of the question in lower case. Acronyms such as WHO and CAN keep their capitals."""
    return {term if term.isupper() and term.lower() in _STOP_WORDS else term.lower() for term in _terms(query)}


def _text(entity: Dict) -> str:
    return f"{entity['name'] or ''} {entity['description'] or ''}"


def _whole_words(words: Set[str], text: str) -> Set[str]:
    return words & {*re.findall(r"\w+", text), *re.findall(r"\w+", text.lower())}


def _match_score(words: Set[str], text: str) -> int:
    """Count the words in the text. A whole word counts a bit more than a part of one ("bus" in "business")."""
    whole = _whole_words(words, text)
    return 10 * len(whole | {word for word in words if word in text.lower()}) + len(whole)


def _rank_entities(query: str, entities: List[Dict]) -> List[Dict]:
    """Put entities named in the question first, then names that share a word with it, then descriptions."""
    words = _words(query)
    keywords = words - _STOP_WORDS

    def order(entity):
        name = entity["name"] or ""
        return (not _is_named(name, query), -len(_whole_words(keywords, name)), -_match_score(keywords, _text(entity)),
                -_match_score(words, name), name, entity["source"] or "")

    ranked = sorted(entities, key=order)
    # The answer starts from the first three hits. A name found in several documents takes only one of them.
    first = {}
    for entity in ranked:
        first.setdefault((entity["name"] or "").lower(), entity)
    start = list(first.values())[:3]
    return start + [entity for entity in ranked if entity not in start]


class KnowledgeGraphManager:
    """Manages the Neo4j knowledge graph for RAG."""
    
    def __init__(self, uri: str, user: str, password: str):
        self.driver = GraphDatabase.driver(uri, auth=(user, password))
    
    def close(self):
        self.driver.close()
    
    def clear_graph(self):
        """Clear all nodes and relationships."""
        with self.driver.session() as session:
            session.run("MATCH (n) DETACH DELETE n")
    
    def add_entity(self, entity: Entity):
        """Add an entity to the knowledge graph."""
        with self.driver.session() as session:
            session.run(
                """
                MERGE (e:Entity {id: $id})
                SET e.name = $name,
                    e.type = $entity_type,
                    e.description = $description,
                    e.source_doc = $source_doc,
                    e.source_chunk = $source_chunk
                """,
                id=entity.id,
                name=entity.name,
                entity_type=entity.entity_type,
                description=entity.description,
                source_doc=entity.source_doc,
                source_chunk=entity.source_chunk
            )
    
    def add_relationship(self, rel: Relationship):
        """Add a relationship between entities."""
        with self.driver.session() as session:
            session.run(
                """
                MATCH (a:Entity {id: $source_id})
                MATCH (b:Entity {id: $target_id})
                MERGE (a)-[r:RELATES_TO {type: $rel_type}]->(b)
                SET r.description = $description,
                    r.source_doc = $source_doc
                """,
                source_id=_entity_id(rel.source, rel.source_doc),
                target_id=_entity_id(rel.target, rel.source_doc),
                rel_type=rel.relation_type,
                description=rel.description,
                source_doc=rel.source_doc
            )
    
    def find_related_entities(self, entity_name: str, source_doc: str, hops: int = 2) -> List[Dict]:
        """Find entities related within N hops, with full provenance."""
        with self.driver.session() as session:
            result = session.run(
                f"""
                MATCH path = (start:Entity {{id: $id}})-[*1..{hops}]-(related:Entity)
                RETURN related.name as name,
                       related.description as description,
                       related.source_doc as source,
                       related.source_chunk as chunk,
                       [r in relationships(path) | r.description] as path_descriptions
                LIMIT 20
                """,
                id=_entity_id(entity_name, source_doc)
            )
            return [dict(record) for record in result]
    
    def semantic_search(self, query: str) -> List[Dict]:
        """Search for relevant entities based on query, best match first."""
        # CONTAINS on the whole question can never match an entity name/description,
        # so match any term (case-insensitively) instead of the full raw query.
        with self.driver.session() as session:
            # Simple text matching (in production, use vector embeddings)
            result = session.run(
                """
                MATCH (e:Entity)
                WHERE e.name IN $names  // also finds short names such as AI
                   OR any(t IN $terms WHERE toLower(e.name) CONTAINS toLower(t)
                                         OR toLower(e.description) CONTAINS toLower(t))
                RETURN e.name as name,
                       e.description as description,
                       e.source_doc as source,
                       e.source_chunk as chunk,
                       e.type as type
                """,
                terms=_terms(query), names=re.findall(r"\w+", query)
            )
            return _rank_entities(query, [dict(record) for record in result])[:10]


# ============================================================================
# LLM-based Entity Extraction
# ============================================================================

def _source_excerpt(text: str, name: str) -> str:
    """Center the citation on the first mention, falling back to the document preview for aliases."""
    limit = 200
    if len(text) <= limit:
        return text

    name = name.strip() if isinstance(name, str) else ""
    match = name and re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.IGNORECASE)
    if not match:
        return text[:limit] + "..."

    padding = max(0, (limit - len(match.group())) // 2)
    start = min(max(0, match.start() - padding), len(text) - limit)
    end = start + limit
    return ("..." if start else "") + text[start:end] + ("..." if end < len(text) else "")


def extract_entities_with_llm(text: str, source_doc: str, model: str = "llama3.2") -> Tuple[List[Entity], List[Relationship]]:
    """Use LLM to extract entities and relationships from text."""
    
    extraction_prompt = f"""Analyze the following text and extract:
1. KEY ENTITIES (people, organizations, concepts, technologies, events)
2. RELATIONSHIPS between these entities

For each entity, provide:
- name: The entity name
- type: Category (PERSON, ORGANIZATION, CONCEPT, TECHNOLOGY, EVENT, LOCATION)
- description: Brief description based on the text

For each relationship, provide:
- source: Source entity name
- target: Target entity name  
- type: Relationship type (e.g., WORKS_FOR, CREATED, USES, LOCATED_IN)
- description: Description of how they relate

TEXT:
{text}

Respond in JSON format:
{{
  "entities": [
    {{"name": "...", "type": "...", "description": "..."}}
  ],
  "relationships": [
    {{"source": "...", "target": "...", "type": "...", "description": "..."}}
  ]
}}
"""
    
    try:
        response = ollama_client.chat(
            model=model,
            messages=[{"role": "user", "content": extraction_prompt}],
            format="json"
        )
        
        data = json.loads(response['message']['content'])
        
        entities = []
        for e in data.get('entities', []):
            entity_id = _entity_id(e['name'], source_doc)
            entities.append(Entity(
                id=entity_id,
                name=e['name'],
                entity_type=e['type'],
                description=e['description'],
                source_doc=source_doc,
                source_chunk=_source_excerpt(text, e['name'])
            ))
        
        relationships = []
        for r in data.get('relationships', []):
            relationships.append(Relationship(
                source=r['source'],
                target=r['target'],
                relation_type=r['type'],
                description=r['description'],
                source_doc=source_doc
            ))
        
        return entities, relationships
    
    except Exception as e:
        st.warning(f"Entity extraction error: {e}")
        return [], []


# ============================================================================
# Multi-hop RAG with Citations
# ============================================================================

def generate_answer_with_citations(
    query: str,
    graph: KnowledgeGraphManager,
    model: str = "llama3.2"
) -> AnswerWithCitations:
    """Generate an answer and match its inline references to the graph context."""
    
    reasoning_trace = []
    citations = []
    
    # Step 1: Initial semantic search
    reasoning_trace.append(f"🔍 Searching knowledge graph for: '{query}'")
    initial_results = graph.semantic_search(query)
    
    if not initial_results:
        return AnswerWithCitations(
            answer="I couldn't find relevant information in the knowledge graph.",
            citations=[],
            reasoning_trace=reasoning_trace
        )
    
    reasoning_trace.append(f"📊 Found {len(initial_results)} initial entities")
    
    # Step 2: Multi-hop expansion
    all_context = []
    seen_context = set()
    for entity in initial_results[:3]:
        # One name can have a hit in several documents. Expand those that fit the question together, once.
        hits = [hit for hit in initial_results if (hit['name'] or "").lower() == (entity['name'] or "").lower()
                and (hit is entity or _is_named(hit['name'] or "", query)
                     or _match_score(_words(query) - _STOP_WORDS, _text(hit)))]
        if entity is not hits[0]:
            continue
        reasoning_trace.append(f"🔗 Expanding from entity: {entity['name']}")
        related = [rel for hit in hits for rel in graph.find_related_entities(hit['name'], hit['source'], hops=2)]
        
        # Exact retrieval hits are evidence even when they have no graph edges.
        for rel in [*hits, *related]:
            identity = (rel['name'], rel['source'], rel['chunk'])
            if identity in seen_context:
                continue
            seen_context.add(identity)
            all_context.append({
                "entity": rel['name'],
                "description": rel['description'],
                "source": rel['source'],
                "chunk": rel['chunk'],
                "path": rel.get('path_descriptions', [])
            })
            reasoning_trace.append(f"  → Found related: {rel['name']}")
    
    # Step 3: Build context with source tracking
    context_parts = []
    source_map = {}
    
    for i, ctx in enumerate(all_context):
        source_key = f"[{i+1}]"
        context_parts.append(f"{source_key} {ctx['entity']}: {ctx['description']}")
        source_map[source_key] = {
            "document": ctx['source'],
            "text": ctx['chunk'],
            "entity": ctx['entity']
        }
    
    context_text = "\n".join(context_parts)
    reasoning_trace.append(f"📝 Built context from {len(context_parts)} sources")
    
    # Step 4: Generate answer with citation requirements
    answer_prompt = f"""Based on the following knowledge graph context, answer the question.
IMPORTANT: For each claim you make, cite the source using [N] notation.

CONTEXT:
{context_text}

QUESTION: {query}

Provide a comprehensive answer with inline citations [1], [2], etc. for each claim.
"""
    
    try:
        response = ollama_client.chat(
            model=model,
            messages=[{"role": "user", "content": answer_prompt}]
        )
        answer = response['message']['content']

        # Step 5: Resolve each distinct label in order of first mention.
        references = dict.fromkeys(re.findall(r'\[\d+\]', answer))
        unknown_references = []
        for key in references:
            if key not in source_map:
                unknown_references.append(key)
                continue
            src = source_map[key]
            citations.append(Citation(
                source_id=key,
                source_document=src['document'],
                source_text=src['text'],
                reasoning_path=[f"Entity: {src['entity']}"]
            ))

        reasoning_trace.append(f"Resolved {len(citations)} of {len(references)} distinct source references")

        return AnswerWithCitations(
            answer=answer,
            citations=citations,
            reasoning_trace=reasoning_trace,
            unknown_references=unknown_references
        )
        
    except Exception as e:
        return AnswerWithCitations(
            answer=f"Error generating answer: {e}",
            citations=[],
            reasoning_trace=reasoning_trace
        )


# ============================================================================
# Streamlit UI
# ============================================================================

def main():
    st.set_page_config(
        page_title="Knowledge Graph RAG with Citations",
        page_icon="🔍",
        layout="wide"
    )
    
    st.title("🔍 Knowledge Graph RAG with Verifiable Citations")
    st.markdown("""
    This demo shows how **Knowledge Graph-based RAG** provides:
    - **Multi-hop reasoning** across connected information
    - **Source references** linked to retrieved passages
    - **Transparent reasoning traces** you can audit
    
    Check each cited passage to see whether it supports the claim.
    """)
    
    # Sidebar configuration
    st.sidebar.header("⚙️ Configuration")
    
    neo4j_uri = st.sidebar.text_input("Neo4j URI", "bolt://localhost:7687")
    neo4j_user = st.sidebar.text_input("Neo4j User", "neo4j")
    neo4j_password = st.sidebar.text_input("Neo4j Password", type="password", value="password")
    llm_model = st.sidebar.selectbox("LLM Model", ["llama3.2", "mistral", "phi3"])
    
    # Initialize session state
    if 'graph_initialized' not in st.session_state:
        st.session_state.graph_initialized = False
        st.session_state.documents = []
    
    # Main content
    tab1, tab2, tab3 = st.tabs(["📄 Add Documents", "❓ Ask Questions", "🔬 View Graph"])
    
    with tab1:
        st.header("Step 1: Build Knowledge Graph from Documents")
        
        sample_docs = {
            "AI Research Paper": """
            GraphRAG is a technique developed by Microsoft Research that combines knowledge graphs 
            with retrieval-augmented generation. Unlike traditional RAG which uses vector similarity,
            GraphRAG builds a structured knowledge graph from documents, enabling multi-hop reasoning.
            The technique was introduced by researchers including Darren Edge and Ha Trinh.
            GraphRAG excels at answering complex questions that require connecting information 
            from multiple sources, such as "What are the relationships between different research projects?"
            """,
            "Company Report": """
            Acme Corp was founded in 2020 by Jane Smith and John Doe in San Francisco.
            The company develops AI-powered analytics tools for enterprise customers.
            Their flagship product, DataSense, uses machine learning to analyze business data.
            Jane Smith previously worked at Google as a senior engineer on the TensorFlow team.
            John Doe was a co-founder of StartupX, which was acquired by Microsoft in 2019.
            Acme Corp raised $50 million in Series B funding led by Sequoia Capital.
            """
        }
        
        doc_choice = st.selectbox("Choose sample document:", list(sample_docs.keys()))
        doc_text = st.text_area("Or paste your own document:", sample_docs[doc_choice], height=200)
        doc_name = st.text_input("Document name:", doc_choice)
        
        if st.button("🔨 Extract & Add to Knowledge Graph"):
            with st.spinner("Extracting entities and relationships..."):
                try:
                    graph = KnowledgeGraphManager(neo4j_uri, neo4j_user, neo4j_password)
                    entities, relationships = extract_entities_with_llm(doc_text, doc_name, llm_model)
                    
                    for entity in entities:
                        graph.add_entity(entity)
                    
                    for rel in relationships:
                        graph.add_relationship(rel)
                    
                    graph.close()
                    
                    st.success(f"✅ Extracted {len(entities)} entities and {len(relationships)} relationships")
                    
                    with st.expander("View Extracted Entities"):
                        for e in entities:
                            st.write(f"**{e.name}** ({e.entity_type}): {e.description}")
                    
                    with st.expander("View Extracted Relationships"):
                        for r in relationships:
                            st.write(f"{r.source} --[{r.relation_type}]--> {r.target}: {r.description}")
                    
                    st.session_state.graph_initialized = True
                    st.session_state.documents.append(doc_name)
                    
                except Exception as e:
                    st.error(f"Error: {e}")
                    st.info("Make sure Neo4j is running and Ollama has the model pulled.")
    
    with tab2:
        st.header("Step 2: Ask Questions with Citations")
        
        if not st.session_state.graph_initialized:
            st.warning("⚠️ Please add documents to the knowledge graph first.")
        else:
            st.info(f"📚 Knowledge graph contains documents: {', '.join(st.session_state.documents)}")
        
        query = st.text_input("Enter your question:", "What are the key concepts in GraphRAG and who developed it?")
        
        if st.button("🔍 Ask with Citations"):
            with st.spinner("Traversing knowledge graph and generating answer..."):
                try:
                    graph = KnowledgeGraphManager(neo4j_uri, neo4j_user, neo4j_password)
                    result = generate_answer_with_citations(query, graph, llm_model)
                    graph.close()
                    
                    # Display reasoning trace
                    st.subheader("🧠 Reasoning Trace")
                    for step in result.reasoning_trace:
                        st.write(step)
                    
                    # Display answer
                    st.subheader("💬 Answer")
                    st.markdown(result.answer)
                    
                    # Display citations
                    st.subheader("📚 Source Citations")
                    if result.unknown_references:
                        st.warning(f"Unknown source references: {', '.join(result.unknown_references)}")
                    elif not result.citations:
                        st.info("No source references in this answer.")
                    for citation in result.citations:
                        with st.expander(f"{citation.source_id} {citation.source_document}"):
                            st.write(f"**Source Document:** {citation.source_document}")
                            st.write(f"**Source Text:** {citation.source_text}")
                            st.write(f"**Reasoning Path:** {' → '.join(citation.reasoning_path)}")
                        
                except Exception as e:
                    st.error(f"Error: {e}")
    
    with tab3:
        st.header("🔬 Knowledge Graph Visualization")
        st.info("This tab shows the structure of your knowledge graph.")
        
        if st.button("📊 Show Graph Statistics"):
            try:
                graph = KnowledgeGraphManager(neo4j_uri, neo4j_user, neo4j_password)
                with graph.driver.session() as session:
                    node_count = session.run("MATCH (n) RETURN count(n) as count").single()['count']
                    rel_count = session.run("MATCH ()-[r]->() RETURN count(r) as count").single()['count']
                
                col1, col2 = st.columns(2)
                col1.metric("Total Entities", node_count)
                col2.metric("Total Relationships", rel_count)
                
                graph.close()
            except Exception as e:
                st.error(f"Error connecting to Neo4j: {e}")
        
        if st.button("🗑️ Clear Graph"):
            try:
                graph = KnowledgeGraphManager(neo4j_uri, neo4j_user, neo4j_password)
                graph.clear_graph()
                graph.close()
                st.session_state.graph_initialized = False
                st.session_state.documents = []
                st.success("Graph cleared!")
            except Exception as e:
                st.error(f"Error: {e}")


if __name__ == "__main__":
    main()
