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


def expand(state, label, reply, monkeypatch):
    """Expand the node with this label and return the new state and the prompt the model saw."""
    prompts = []
    monkeypatch.setattr(tools, "_get_llm", lambda: SimpleNamespace(
        invoke=lambda prompt: prompts.append(prompt) or SimpleNamespace(content=reply)))
    node = next(n for n in state["nodes"] if n["label"] == label)
    update = tools.expand_node.func(node["id"], SimpleNamespace(state=state, tool_call_id="expand-test")).update
    return {**state, **update}, prompts[-1]


def test_sub_concept_keeps_every_article_its_parent_was_expanded_from(extraction, monkeypatch):
    first = "Tea is a drink brewed from the leaves of Camellia sinensis. " * 3
    second = "Assam tea is grown in India and is known for its malty character. " * 3
    replies = iter(['{"nodes": [{"label": "Tea"}]}', '{"nodes": [{"label": "India"}]}'])
    monkeypatch.setattr(tools, "_get_llm", lambda: SimpleNamespace(
        invoke=lambda prompt: SimpleNamespace(content=next(replies))))
    messages = [SimpleNamespace(type="human", content=first)]
    state = extraction(messages=messages)
    messages.append(SimpleNamespace(type="human", content=second))
    state = extraction(messages=messages, state=state)
    tea = next(n for n in state["nodes"] if n["label"] == "Tea")
    assert tea["sourceDocuments"] == ["pasted content"]

    # Neither article contains the words "Taste Profile", so only the recorded sources can carry them over.
    reply = '{"detail": "Tea, including malty Assam.", "sub_nodes": [{"label": "Taste Profile"}], "sub_edges": []}'
    state, prompt = expand(state, "Tea", reply, monkeypatch)
    assert first in prompt and second in prompt
    both = ["pasted content", "pasted content (2)"]
    assert {n["label"]: n["sourceDocuments"] for n in state["nodes"]} == {
        "Tea": both, "India": ["pasted content (2)"], "Taste Profile": both}

    state, prompt = expand(state, "Taste Profile", '{"detail": "Malty.", "sub_nodes": [{"label": "Maltiness"}]}', monkeypatch)
    assert first in prompt and second in prompt
    assert next(n for n in state["nodes"] if n["label"] == "Maltiness")["sourceDocuments"] == both
    # Expanding again changes nothing: no duplicate names and no new order.
    state, _ = expand(state, "Tea", '{"detail": "Again."}', monkeypatch)
    assert next(n for n in state["nodes"] if n["label"] == "Tea")["sourceDocuments"] == both


def test_expanded_sources_keep_recorded_order_then_upload_order_without_duplicates(monkeypatch):
    docs = [{"name": name, "content": content} for name, content in {
        "a.md": "Mentions Kettle here.", "b.md": "Nothing relevant.", "c.md": "A kettle again.",
        "d.md": "Unrelated."}.items()]
    node = {"id": "n", "label": "Kettle", "type": "concept", "description": "", "detail": "",
            "sourceDocuments": ["removed.md", "b.md", "a.md"]}
    other = {**node, "id": "o", "label": "Other", "sourceDocuments": ["d.md"]}
    state = {"nodes": [node, other], "edges": [], "documents": docs}
    reply = '{"detail": "More", "sub_nodes": [{"label": "Spout"}, {"label": "Lid"}]}'
    state, prompt = expand(state, "Kettle", reply, monkeypatch)
    expected = ["removed.md", "b.md", "a.md", "c.md"]
    sources = {n["label"]: n["sourceDocuments"] for n in state["nodes"]}
    assert sources == {"Kettle": expected, "Other": ["d.md"], "Spout": expected, "Lid": expected}
    assert "[d.md]" not in prompt
    # Each node owns its list, so a later change to one cannot leak into another.
    by_label = {n["label"]: n for n in state["nodes"]}
    assert by_label["Spout"]["sourceDocuments"] is not by_label["Lid"]["sourceDocuments"]
    assert by_label["Spout"]["sourceDocuments"] is not by_label["Kettle"]["sourceDocuments"]
    assert node["sourceDocuments"] == ["removed.md", "b.md", "a.md"]


def test_failed_expansion_leaves_recorded_sources_alone(monkeypatch):
    docs = [{"name": "a.md", "content": "own"}, {"name": "b.md", "content": "Kettle"}]
    node = {"id": "n", "label": "Kettle", "type": "concept", "description": "", "detail": "", "sourceDocuments": ["a.md"]}
    state, _ = expand({"nodes": [node], "edges": [], "documents": docs}, "Kettle", "not JSON", monkeypatch)
    assert state["nodes"] == [node] and node["sourceDocuments"] == ["a.md"]


@pytest.mark.parametrize(
    ("label", "text", "mentioned"),
    [
        ("AI", "L'AI è qui. AI's future, ai.", True),
        ("AI", "éAIé", False),
        ("AI", "e\u0301AIe\u0301", False),  # the same word with combining accents
        ("AI", "MAIN AI_first rAIn", False),
        ("C", "Written in C.", True),
        ("C", "C, C++ and C#", True),
        ("C", "C++ and C# only", False),
        ("C++", "uses C++ (17)", True),
        ("C++", "C+++", False),
        ("C#", "Ported to C#.", True),
        ("A+", "Rated A++", False),
        ("GPT-4", "GPT-4o", False),
        ("GPT-4", "Uses GPT-4.", True),
        ("ИИ", "ВИИЧ", False),
        ("ИИ", "про ИИ.", True),
        ("café", "cafe\u0301 culture", True),
        ("cafe", "café culture", False),
        # Chinese, Japanese and Korean text has no spaces around an embedded term.
        ("AI", "人工知能AI技術", True),
        ("AI", "AI는 중요하다", True),
        ("茶", "紅茶は", True),
        ("ab", "aab abb", False),
        ("aa", "aaa aa", True),
        ("  ", "anything at all", False),
    ],
)
def test_node_label_is_matched_as_a_whole_term(label, text, mentioned):
    assert tools._names({"name": "notes.md", "content": text}, label) is mentioned


def test_file_name_is_matched_as_a_whole_term():
    assert tools._names({"name": "C.md", "content": ""}, "C")
    assert not tools._names({"name": "C++.md", "content": ""}, "C")
    assert tools._names({"name": "auth (2).py", "content": ""}, "auth.py")
