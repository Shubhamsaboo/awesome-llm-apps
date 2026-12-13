import copy
import json
from types import SimpleNamespace

import pytest

from src import tools


@pytest.mark.parametrize("name", ["extract_knowledge", "find_connections", "expand_node"])
def test_relation_identity_is_preserved_across_repeated_tool_runs(name, monkeypatch, tmp_path):
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(tmp_path))
    nodes = [{"id": key, "label": key.upper(), "type": "concept", "description": "",
              "detail": "", "sourceDocuments": []} for key in ("a", "b")]
    original = {"id": "existing", "source": "a", "target": "b", "label": "uses", "weight": 3}
    state = {"nodes": nodes, "edges": [original], "documents": [],
             "messages": [SimpleNamespace(type="human", content="A source document. " * 10)]}
    before = copy.deepcopy(state)
    records = [
        {"source_label": "A", "target_label": "B", "label": "uses"},
        {"source_label": "A", "target_label": "B", "label": "depends_on"},
        {"source_label": "A", "target_label": "B", "label": "depends_on"},
        {"source_label": "B", "target_label": "A", "label": "uses"},
    ]
    reply = {"edges": records, "sub_edges": records}
    monkeypatch.setattr(tools, "_get_llm", lambda: SimpleNamespace(
        invoke=lambda _prompt: SimpleNamespace(content=json.dumps(reply))))
    tool = getattr(tools, name)
    options = {"node_id": "a"} if name == "expand_node" else {}

    first = tool.func(runtime=SimpleNamespace(state=state, tool_call_id="first"), **options).update
    assert [(e["source"], e["target"], e["label"]) for e in first["edges"]] == [
        ("a", "b", "uses"), ("a", "b", "depends_on"), ("b", "a", "uses")]
    assert first["edges"][0] == original
    assert state == before
    next_state = {**state, **first, "messages": state["messages"] + first["messages"]}
    second = tool.func(runtime=SimpleNamespace(state=next_state, tool_call_id="second"), **options).update
    assert second["edges"] == first["edges"]


@pytest.mark.parametrize("name", ["extract_knowledge", "find_connections", "expand_node"])
@pytest.mark.parametrize("legacy_label", [None, "", [], {"unexpected": "value"}])
def test_legacy_labels_are_normalized_for_identity_without_rewriting_state(
    name, legacy_label, monkeypatch, tmp_path
):
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(tmp_path))
    original = {"id": "existing", "source": "a", "target": "b",
                "label": legacy_label, "weight": 3}
    state = {"nodes": [{"id": key, "label": key.upper(), "type": "concept",
                        "description": "", "detail": "", "sourceDocuments": []}
                       for key in ("a", "b")],
             "edges": [original], "documents": [],
             "messages": [SimpleNamespace(type="human", content="Source document. " * 10)]}
    default_label = "part_of" if name == "expand_node" else "related_to"
    edge = {"source_label": "A", "target_label": "B", "label": default_label}
    monkeypatch.setattr(tools, "_get_llm", lambda: SimpleNamespace(invoke=lambda _prompt:
        SimpleNamespace(content=json.dumps({"edges": [edge], "sub_edges": [edge]}))))
    options = {"node_id": "a"} if name == "expand_node" else {}
    before = copy.deepcopy(state)
    result = getattr(tools, name).func(
        runtime=SimpleNamespace(state=state, tool_call_id="legacy"), **options).update
    assert result["edges"] == [original]
    assert state == before
