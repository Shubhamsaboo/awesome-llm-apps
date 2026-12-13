from types import SimpleNamespace
from unittest.mock import Mock

import knowledge_graph_rag as app


def entity(name, source):
    return {"name": name, "source": source, "description": f"Evidence for {name}",
            "chunk": f"Original passage about {name}", "type": "CONCEPT"}


def test_isolated_retrieval_hit_is_available_as_citable_context(monkeypatch):
    seed = entity("Standalone concept", "standalone.txt")
    graph = SimpleNamespace(semantic_search=Mock(return_value=[seed]),
                            find_related_entities=Mock(return_value=[]))
    chat = Mock(return_value={"message": {"content": "The concept is documented [1]."}})
    monkeypatch.setattr(app.ollama_client, "chat", chat)
    result = app.generate_answer_with_citations("What is the concept?", graph)
    prompt = chat.call_args.kwargs["messages"][0]["content"]
    assert "[1] Standalone concept: Evidence for Standalone concept" in prompt
    assert len(result.citations) == 1
    assert result.citations[0].source_document == "standalone.txt"
    assert result.citations[0].source_text == seed["chunk"]


def test_seeds_and_shared_neighbors_each_get_one_source_number(monkeypatch):
    first, second, neighbor = entity("First", "one.txt"), entity("Second", "two.txt"), entity("Neighbor", "three.txt")
    graph = SimpleNamespace(semantic_search=Mock(return_value=[first, second]),
                            find_related_entities=Mock(side_effect=[[neighbor, first], [neighbor]]))
    chat = Mock(return_value={"message": {"content": "Evidence [1], [2], and [3]."}})
    monkeypatch.setattr(app.ollama_client, "chat", chat)
    result = app.generate_answer_with_citations("question", graph)
    prompt = chat.call_args.kwargs["messages"][0]["content"]
    for name in ("First", "Second", "Neighbor"):
        assert prompt.count(f": Evidence for {name}") == 1
    assert {citation.source_document for citation in result.citations} == {"one.txt", "two.txt", "three.txt"}


def test_same_name_in_different_source_documents_remains_distinct(monkeypatch):
    seeds = [entity("Shared name", "one.txt"), entity("Shared name", "two.txt")]
    graph = SimpleNamespace(semantic_search=Mock(return_value=seeds),
                            find_related_entities=Mock(return_value=[]))
    monkeypatch.setattr(app.ollama_client, "chat", Mock(
        return_value={"message": {"content": "First source [1], second source [2]."}}))
    result = app.generate_answer_with_citations("question", graph)
    assert {citation.source_document for citation in result.citations} == {"one.txt", "two.txt"}


def test_no_retrieval_hits_does_not_call_the_model(monkeypatch):
    graph = SimpleNamespace(semantic_search=Mock(return_value=[]))
    chat = Mock()
    monkeypatch.setattr(app.ollama_client, "chat", chat)
    result = app.generate_answer_with_citations("question", graph)
    assert result.citations == []
    assert "couldn't find" in result.answer
    chat.assert_not_called()
