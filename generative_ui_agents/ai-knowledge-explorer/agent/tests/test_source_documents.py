"""Keep original source text available to expand_node after extraction."""
from types import SimpleNamespace

import pytest

from src import tools


@pytest.fixture
def extraction(monkeypatch, tmp_path):
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(tmp_path))
    upload_dir = tmp_path / "knowledge-explorer-uploads"
    upload_dir.mkdir()
    monkeypatch.setattr(
        tools, "_get_llm",
        lambda: SimpleNamespace(invoke=lambda prompt: SimpleNamespace(
            content='{"nodes": [{"label": "Example"}], "edges": []}'
        )),
    )

    def run(files=None, messages=None, state=None):
        for name, content in (files or {}).items():
            (upload_dir / name).write_text(content, encoding="utf-8")
        runtime = SimpleNamespace(
            state={**(state or {}), "messages": messages or []}, tool_call_id="source-test"
        )
        return tools.extract_knowledge.func(runtime).update

    return run


def test_markdown_horizontal_rule_does_not_truncate_source(extraction):
    content = "First section.\n\n---\n\nSecond section with important details."
    result = extraction({"1234-report.md": content})
    assert result["documents"][0]["content"] == content


def test_marker_like_source_text_does_not_mix_documents(extraction):
    first = "First document.\n\n--- second.txt ---\nThis belongs to the first document."
    second = "This is the actual second document."
    result = extraction({"1234-first.txt": first, "5678-second.txt": second})
    docs = {doc["name"]: doc["content"] for doc in result["documents"]}
    assert docs == {"first.txt": first, "second.txt": second}


def test_pasted_source_is_saved_for_node_expansion(extraction):
    content = "A fictional pasted source document. " * 5
    message = SimpleNamespace(type="human", content=content)
    result = extraction(messages=[message])
    assert result["documents"][0]["name"] == "pasted content"
    assert result["documents"][0]["content"] == content
    assert result["nodes"][0]["sourceDocuments"] == ["pasted content"]


def test_original_unicode_and_whitespace_are_preserved(extraction):
    content = "  Müller and شاہ\n\nOriginal source whitespace.\n\n"
    result = extraction({"1234-report.txt": content})
    assert result["documents"][0]["content"] == content


def test_expansion_receives_full_extracted_source(extraction, monkeypatch):
    content = "First section.\n\n---\n\nDetails needed for a deeper explanation."
    state = extraction({"1234-report.md": content})
    prompts = []

    def invoke(prompt):
        prompts.append(prompt)
        return SimpleNamespace(content='{"detail": "More detail", "sub_nodes": [], "sub_edges": []}')

    monkeypatch.setattr(tools, "_get_llm", lambda: SimpleNamespace(invoke=invoke))
    runtime = SimpleNamespace(state=state, tool_call_id="expand-test")
    tools.expand_node.func(state["nodes"][0]["id"], runtime)
    assert content in prompts[0]


def test_second_pasted_article_is_kept_and_used_for_expansion(extraction, monkeypatch):
    first, second = "First pasted article. " * 10, "Second pasted article. " * 10
    replies = iter(['{"nodes": [{"label": "One"}]}', '{"nodes": [{"label": "Two"}]}', '{"nodes": []}', '{"detail": "More"}'])
    prompts = []

    def invoke(prompt):
        prompts.append(prompt)
        return SimpleNamespace(content=next(replies))

    monkeypatch.setattr(tools, "_get_llm", lambda: SimpleNamespace(invoke=invoke))
    messages = [SimpleNamespace(type="human", content=first)]
    state = extraction(messages=messages)
    messages.append(SimpleNamespace(type="human", content=second))
    state = extraction(messages=messages, state=state)
    # Running again on the same text must not add another copy.
    state = extraction(messages=messages, state=state)
    assert [(d["name"], d["content"]) for d in state["documents"]] == [
        ("pasted content", first), ("pasted content (2)", second)]

    node = next(n for n in state["nodes"] if n["label"] == "Two")
    tools.expand_node.func(node["id"], SimpleNamespace(state=state, tool_call_id="expand-test"))
    assert second in prompts[-1] and first not in prompts[-1]


def test_uploads_that_share_a_name_keep_their_own_text(extraction, monkeypatch):
    prompts = []
    reply = SimpleNamespace(content='{"nodes": []}')
    monkeypatch.setattr(tools, "_get_llm", lambda: SimpleNamespace(
        invoke=lambda prompt: prompts.append(prompt) or reply))
    state = extraction({"1234-notes.md": "Monday", "1235-notes.md": "Tuesday"})
    state = extraction({"1236-notes.md": "Wednesday"}, state=state)
    assert [(d["name"], d["content"]) for d in state["documents"]] == [
        ("notes.md", "Monday"), ("notes (2).md", "Tuesday"), ("notes (3).md", "Wednesday")]
    # The model still sees the real file name, so an edited file gets no second module node.
    assert "--- notes.md ---\nWednesday" in prompts[-1]


def test_expansion_uses_every_document_that_names_the_node(extraction, monkeypatch):
    node = {"id": "n", "type": "concept", "description": "", "detail": "", "sourceDocuments": ["a.md"]}
    docs = [{"name": name, "content": content} for name, content in {
        "a.md": "own text", "b.md": "about langgraph.", "c.md": "about LangGraphs", "d.md": "uses C++ (17)",
        "auth.py": "version 1", "auth (2).py": "version 2"}.items()]
    prompts = []
    monkeypatch.setattr(tools, "_get_llm", lambda: SimpleNamespace(
        invoke=lambda prompt: prompts.append(prompt) or SimpleNamespace(content='{"detail": "More"}')))

    def sources(label):
        state = {"nodes": [{**node, "label": label}], "documents": docs}
        tools.expand_node.func("n", SimpleNamespace(state=state, tool_call_id="expand-test"))
        return [d["name"] for d in docs if f"[{d['name']}]: {d['content']}" in prompts[-1]]

    assert sources("LangGraph") == ["a.md", "b.md"]
    assert sources("auth.py") == ["a.md", "auth.py", "auth (2).py"]
    assert sources("C++ (17)") == ["a.md", "d.md"]


def test_same_file_twice_is_stored_once_and_taken_names_are_skipped(extraction):
    state = extraction({"1-notes.md": "One", "2-notes.md": "One", "3-notes (2).md": "Two", "4-notes.md": "Three"})
    names = ["notes.md", "notes (2).md", "notes (3).md"]
    assert [d["name"] for d in state["documents"]] == names
    assert state["nodes"][0]["sourceDocuments"] == names
