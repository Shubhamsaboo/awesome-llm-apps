import json
import os
import re
import unicodedata
import uuid
from typing import Any

from langchain.tools import tool, ToolRuntime
from langchain.messages import ToolMessage
from langgraph.types import Command

from src.llm import build_chat_model


def _get_llm():
    return build_chat_model(temperature=0.3)


def _strip_code_fence(content: str) -> str:
    """Remove a leading ```/```json fence and trailing ``` if present."""
    content = content.strip()
    if content.startswith("```"):
        _, _, rest = content.partition("\n")
        content = rest.rsplit("```", 1)[0]
    return content.strip()


def _items(data: dict, key: str) -> list:
    """Return the objects in a list field of a parsed reply, skipping anything else."""
    value = data.get(key)
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _label(item: dict, *keys: str) -> str:
    """Return the first string value among `keys`, or "" when the reply has none."""
    for key in keys:
        value = item.get(key)
        if isinstance(value, str):
            return value
    return ""


def _edge_labels(edge_data: dict) -> tuple[str, str]:
    """Read an edge's endpoint labels.

    The prompts ask for `source_label` and `target_label`, but the graph state stores
    edges with `source` and `target`, and a model may answer in that shape too.
    """
    return (
        _label(edge_data, "source_label", "source"),
        _label(edge_data, "target_label", "target"),
    )


def _weight(value: Any, default: int) -> int:
    """Return an integer edge weight on the 1-3 scale the prompts describe.

    Models sometimes answer with a string ("3") or an out-of-range number, and a
    non-numeric value must not reach the graph renderer.
    """
    if isinstance(value, bool):
        return default
    try:
        weight = int(float(value))
    except (TypeError, ValueError, OverflowError):
        return default
    return min(3, max(1, weight))


def _additional_edges(records, label_to_id, existing_edges, default_label, default_weight):
    """Keep one stable edge per directed, labelled relationship."""
    identities = {(edge["source"], edge["target"], _label(edge, "label") or default_label)
                  for edge in existing_edges}
    additions = []
    for record in records:
        source_label, target_label = _edge_labels(record)
        source = label_to_id.get(source_label.lower())
        target = label_to_id.get(target_label.lower())
        label = _label(record, "label") or default_label
        identity = (source, target, label)
        if source and target and identity not in identities:
            additions.append({
                "id": str(uuid.uuid4())[:8], "source": source, "target": target,
                "label": label, "weight": _weight(record.get("weight"), default_weight),
            })
            identities.add(identity)
    return additions


def _upload_name(path: str) -> str:
    """Drop only the generated ``<timestamp>-`` prefix from an upload filename."""
    return re.sub(r"^\d+-", "", os.path.basename(path))


def _source_name(name: str, content: str, sources: dict[str, str]) -> str:
    """Number a source whose name is already taken by different text."""
    stem, ext = os.path.splitext(name)
    candidate, n = name, 2
    while sources.get(candidate, content) != content:
        candidate = f"{stem} ({n}){ext}"
        n += 1
    return candidate


# Scripts written without spaces between words, where a neighbouring character
# does not make a label part of a longer word ("人工知能AI技術", "AI는").
_UNSPACED_SCRIPTS = ("CJK", "HIRAGANA", "KATAKANA", "HANGUL", "THAI", "LAO", "KHMER", "MYANMAR")


def _continues_word(char: str) -> bool:
    """Whether a character next to a label makes the label part of a longer word."""
    if char == "_" or char.isdecimal() or unicodedata.category(char).startswith("M"):
        return True
    return char.isalnum() and not unicodedata.name(char, "").startswith(_UNSPACED_SCRIPTS)


def _names(doc: dict, label: str) -> bool:
    """Whether a document's text or original file name mentions the label as a whole term.

    "AI" is not a mention inside "MAIN" or "éAIé", and "C" is not one inside "C++" or "C#".
    """
    label = unicodedata.normalize("NFC", label).strip()
    if not label:
        return False
    original_name = re.sub(r" \(\d+\)(?=(\.[^.]*)?$)", "", doc["name"])
    text = unicodedata.normalize("NFC", f"{original_name}\n{doc['content']}")
    # The lookahead finds every occurrence, including ones that overlap a rejected one.
    for match in re.finditer(f"(?=({re.escape(label)}))", text, re.IGNORECASE):
        start, end = match.span(1)
        if start and _continues_word(text[start - 1]):
            continue
        if end < len(text) and (text[end] in "+#" or _continues_word(text[end])):
            continue
        return True
    return False


def _effective_sources(node: dict, docs: list[dict]) -> tuple[list[dict], list[str]]:
    """Documents to read for a node, and the source names the node and its children keep.

    The names keep the node's recorded order, then add each further document that
    mentions the node in upload order, once.
    """
    recorded = node.get("sourceDocuments", [])
    source_docs = [d for d in docs if d["name"] in recorded or _names(d, node["label"])]
    return source_docs, list(dict.fromkeys([*recorded, *(d["name"] for d in source_docs)]))


@tool
def extract_knowledge(runtime: ToolRuntime[Any]) -> Command:
    """Extract entities and relationships from uploaded documents or source code files. ALWAYS call this tool when the user adds files. Do not extract knowledge yourself."""

    import glob
    import tempfile

    existing_nodes = runtime.state.get("nodes", [])
    existing_edges = runtime.state.get("edges", [])

    upload_dir = os.path.join(tempfile.gettempdir(), "knowledge-explorer-uploads")
    all_content = ""
    doc_names = []
    existing_docs = runtime.state.get("documents", [])
    source_content = {d["name"]: d["content"] for d in existing_docs}
    consumed_uploads = []

    if os.path.isdir(upload_dir):
        for fpath in sorted(glob.glob(os.path.join(upload_dir, "*"))):
            try:
                with open(fpath, "r", encoding="utf-8") as f:
                    content = f.read()
                upload_name = _upload_name(fpath)
                all_content += f"\n\n--- {upload_name} ---\n{content}"
                name = _source_name(upload_name, content, source_content)
                doc_names.append(name)
                source_content[name] = content
                consumed_uploads.append(fpath)
            except Exception as e:
                print(f"[knowledge-explorer] Skipping unreadable file {fpath!a}: {e!a}")
                continue

    if not all_content.strip():
        messages = runtime.state.get("messages", [])
        for msg in reversed(messages):
            if hasattr(msg, "content") and isinstance(msg.content, str) and len(msg.content) > 100:
                if hasattr(msg, "type") and msg.type == "human":
                    all_content = msg.content
                    name = _source_name("pasted content", msg.content, source_content)
                    doc_names = [name]
                    source_content[name] = msg.content
                    break

    if not all_content.strip():
        return Command(update={
            "messages": [ToolMessage(
                content="No content to process.",
                tool_call_id=runtime.tool_call_id
            )]
        })

    doc_names = list(dict.fromkeys(n for n in doc_names if n))

    existing_labels = {n["label"].lower() for n in existing_nodes}

    code_extensions = {".py", ".ts", ".tsx", ".js", ".jsx", ".java", ".go", ".rs", ".rb", ".vue", ".svelte", ".c", ".cpp", ".h", ".cs", ".swift", ".kt"}
    is_code = any(
        os.path.splitext(name)[1].lower() in code_extensions
        for name in doc_names
        if "." in name
    )

    llm = _get_llm()

    if is_code:
        extraction_prompt = f"""Analyze the following source code files and extract a knowledge graph of the codebase structure.

SOURCE CODE:
{all_content}

EXISTING NODES (avoid duplicates): {json.dumps([n["label"] for n in existing_nodes])}

Return ONLY valid JSON with this exact structure:
{{
  "nodes": [
    {{
      "label": "Node Name",
      "type": "module|class|function|variable|concept",
      "description": "One sentence description"
    }}
  ],
  "edges": [
    {{
      "source_label": "Source Node Name",
      "target_label": "Target Node Name",
      "label": "relationship type",
      "weight": 1
    }}
  ]
}}

RULES:
- Extract the structural elements: modules/files, classes, key functions, important constants/variables.
- 5-10 nodes per file. Focus on the public API and architecture, not every helper.
- Node types: module (file or package), class (class or interface), function (function or method), variable (important constant, config, or export), concept (design pattern or architectural idea).
- Relationship types for code: imports, exports, extends, implements, calls, returns, depends_on, defines, instantiates, part_of.
- Edge weights: 1=weak reference, 2=direct usage, 3=core dependency.
- If a node with the same label already exists, skip it.
- Return ONLY the JSON, no explanation."""
    else:
        extraction_prompt = f"""Analyze the following documents and extract a knowledge graph.

DOCUMENTS:
{all_content}

EXISTING NODES (avoid duplicates): {json.dumps([n["label"] for n in existing_nodes])}

Return ONLY valid JSON with this exact structure:
{{
  "nodes": [
    {{
      "label": "Node Name",
      "type": "entity|concept|theme",
      "description": "One sentence description"
    }}
  ],
  "edges": [
    {{
      "source_label": "Source Node Name",
      "target_label": "Target Node Name",
      "label": "relationship type (uses, extends, contradicts, part_of, causes, etc.)",
      "weight": 1
    }}
  ]
}}

RULES:
- Extract 5-8 nodes per document. Group related items.
- Prefer interesting relationships (contradicts, extends, causes) over flat "mentions".
- If a node with the same label already exists, skip it.
- Node types: entity (person, org, product), concept (idea, pattern, technique), theme (cross-cutting topic).
- Edge weights: 1=weak, 2=moderate, 3=strong.
- Return ONLY the JSON, no explanation."""

    response = llm.invoke(extraction_prompt)
    content = response.content.strip()

    content = _strip_code_fence(content)

    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        data = None
    if not isinstance(data, dict):
        return Command(update={
            "messages": [ToolMessage(
                content="Failed to parse extraction results. Try again.",
                tool_call_id=runtime.tool_call_id
            )]
        })

    new_nodes = []
    label_to_id = {n["label"].lower(): n["id"] for n in existing_nodes}

    for node_data in _items(data, "nodes"):
        label = _label(node_data, "label")
        if not label or label.lower() in existing_labels:
            continue
        node_id = str(uuid.uuid4())[:8]
        label_to_id[label.lower()] = node_id
        existing_labels.add(label.lower())
        new_nodes.append({
            "id": node_id,
            "label": label,
            "type": node_data.get("type", "concept"),
            "description": node_data.get("description", ""),
            "detail": "",
            "sourceDocuments": doc_names,
        })

    new_edges = _additional_edges(
        _items(data, "edges"), label_to_id, existing_edges, "related_to", 1)

    existing_doc_names = {d["name"] for d in existing_docs}
    updated_docs = list(existing_docs)
    for name in doc_names:
        if name not in existing_doc_names:
            updated_docs.append({
                "id": str(uuid.uuid4())[:8],
                "name": name,
                "content": source_content[name],
                "status": "extracted",
            })

    result = Command(update={
        "documents": updated_docs,
        "nodes": existing_nodes + new_nodes,
        "edges": existing_edges + new_edges,
        "processingStatus": "ready",
        "messages": [ToolMessage(
            content=f"Extracted {len(new_nodes)} nodes and {len(new_edges)} relationships from {len(doc_names)} document(s).",
            tool_call_id=runtime.tool_call_id
        )]
    })

    # Keep source files available for a retry if the model call, parsing, or
    # graph construction fails. Only clean up files included in this result.
    for fpath in consumed_uploads:
        try:
            os.remove(fpath)
        except OSError as e:
            print(f"[knowledge-explorer] Could not remove processed upload {fpath!a}: {e!a}")

    return result


@tool
def find_connections(runtime: ToolRuntime[Any]) -> Command:
    """Find additional relationships between existing nodes.
    Call this after extraction to discover deeper connections."""

    nodes = runtime.state.get("nodes", [])
    existing_edges = runtime.state.get("edges", [])

    if len(nodes) < 2:
        return Command(update={
            "messages": [ToolMessage(
                content="Need at least 2 nodes to find connections.",
                tool_call_id=runtime.tool_call_id
            )]
        })

    node_descriptions = "\n".join(
        f"- {n['label']} ({n['type']}): {n['description']}" for n in nodes
    )

    llm = _get_llm()
    prompt = f"""Given these knowledge graph nodes, find additional meaningful relationships between them.

NODES:
{node_descriptions}

EXISTING EDGES (don't duplicate):
{json.dumps([(e['source'], e['target'], e['label']) for e in existing_edges])}

Return ONLY valid JSON:
{{
  "edges": [
    {{
      "source_label": "Source Node Name",
      "target_label": "Target Node Name",
      "label": "relationship (contradicts, extends, causes, enables, part_of, etc.)",
      "weight": 2
    }}
  ]
}}

Focus on non-obvious connections. Prefer "contradicts", "extends", "causes" over "related_to"."""

    response = llm.invoke(prompt)
    content = response.content.strip()
    content = _strip_code_fence(content)

    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        data = None
    if not isinstance(data, dict):
        return Command(update={
            "messages": [ToolMessage(
                content="Failed to parse connections.",
                tool_call_id=runtime.tool_call_id
            )]
        })

    label_to_id = {n["label"].lower(): n["id"] for n in nodes}
    new_edges = _additional_edges(
        _items(data, "edges"), label_to_id, existing_edges, "related_to", 1)

    return Command(update={
        "edges": existing_edges + new_edges,
        "messages": [ToolMessage(
            content=f"Found {len(new_edges)} additional connection(s).",
            tool_call_id=runtime.tool_call_id
        )]
    })


@tool
def expand_node(node_id: str, runtime: ToolRuntime[Any]) -> Command:
    """Deep-dive into a specific node. Extracts sub-concepts and adds
    detail from source documents. Call when the user clicks to expand a node."""

    nodes = runtime.state.get("nodes", [])
    edges = runtime.state.get("edges", [])
    docs = runtime.state.get("documents", [])

    target = next((n for n in nodes if n["id"] == node_id), None)
    if not target:
        return Command(update={
            "messages": [ToolMessage(
                content=f"Node {node_id} not found.",
                tool_call_id=runtime.tool_call_id
            )]
        })

    # A document added before or after this node may cover it too.
    source_docs, source_names = _effective_sources(target, docs)
    doc_context = "\n".join(f"[{d['name']}]: {d['content']}" for d in source_docs) if source_docs else "No source documents available."

    is_code_node = target['type'] in ("module", "class", "function", "variable")

    llm = _get_llm()

    if is_code_node:
        prompt = f"""Deep-dive into the code element "{target['label']}" ({target['type']}).
Current description: {target['description']}

Source material:
{doc_context}

Return ONLY valid JSON:
{{
  "detail": "A detailed 2-3 sentence explanation of what this code element does, its purpose, and how it fits into the codebase.",
  "sub_nodes": [
    {{
      "label": "Sub-element Name",
      "type": "function|class|variable|concept",
      "description": "One sentence"
    }}
  ],
  "sub_edges": [
    {{
      "source_label": "Parent or Sub-element Name",
      "target_label": "Sub-element Name",
      "label": "defines|calls|returns|depends_on|part_of",
      "weight": 2
    }}
  ]
}}

For modules: extract key exports, classes, and functions.
For classes: extract methods, properties, and parent classes.
For functions: extract parameters, return types, and called functions.
Extract 2-4 sub-elements that aren't already in the graph.
Existing node labels: {json.dumps([n['label'] for n in nodes])}"""
    else:
        prompt = f"""Deep-dive into the concept "{target['label']}" ({target['type']}).
Current description: {target['description']}

Source material:
{doc_context}

Return ONLY valid JSON:
{{
  "detail": "A detailed 2-3 sentence explanation of this concept based on the source material.",
  "sub_nodes": [
    {{
      "label": "Sub-concept Name",
      "type": "concept",
      "description": "One sentence"
    }}
  ],
  "sub_edges": [
    {{
      "source_label": "Parent or Sub-concept Name",
      "target_label": "Sub-concept Name",
      "label": "part_of|enables|uses",
      "weight": 2
    }}
  ]
}}

Extract 2-4 sub-concepts that aren't already in the graph.
Existing node labels: {json.dumps([n['label'] for n in nodes])}"""

    response = llm.invoke(prompt)
    content = response.content.strip()
    content = _strip_code_fence(content)

    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        data = None
    if not isinstance(data, dict):
        return Command(update={
            "messages": [ToolMessage(
                content="Failed to parse expansion results.",
                tool_call_id=runtime.tool_call_id
            )]
        })

    existing_labels = {n["label"].lower() for n in nodes}
    label_to_id = {n["label"].lower(): n["id"] for n in nodes}

    updated_nodes = []
    for n in nodes:
        if n["id"] == node_id:
            # The detail was written from every document in the prompt, so credit them all.
            updated_nodes.append({
                **n,
                "detail": data.get("detail", n.get("detail", "")),
                "sourceDocuments": source_names,
            })
        else:
            updated_nodes.append(n)

    new_nodes = []
    for sub in _items(data, "sub_nodes"):
        label = _label(sub, "label")
        if label and label.lower() not in existing_labels:
            nid = str(uuid.uuid4())[:8]
            label_to_id[label.lower()] = nid
            existing_labels.add(label.lower())
            new_nodes.append({
                "id": nid,
                "label": label,
                "type": sub.get("type", "concept"),
                "description": sub.get("description", ""),
                "detail": "",
                "sourceDocuments": list(source_names),
            })

    new_edges = _additional_edges(
        _items(data, "sub_edges"), label_to_id, edges, "part_of", 2)

    return Command(update={
        "nodes": updated_nodes + new_nodes,
        "edges": edges + new_edges,
        "selectedNodeId": node_id,
        "messages": [ToolMessage(
            content=f"Expanded '{target['label']}' with {len(new_nodes)} sub-concept(s).",
            tool_call_id=runtime.tool_call_id
        )]
    })


knowledge_tools = [extract_knowledge, find_connections, expand_node]
