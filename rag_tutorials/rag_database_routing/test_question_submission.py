"""Upload, ask and delete on the real Streamlit page, with real widget behaviour.

Offline: python -m pytest test_question_submission.py. The page runs under
Streamlit's AppTest, so reruns, the question form and widget keys behave as in
a browser. Qdrant is in memory; the embeddings, chat model, router reply and
the web search client are stand-ins that record what they were asked.
Needs a Streamlit version whose AppTest supports file uploads.
"""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from agno.run.base import RunStatus
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
import pytest
from qdrant_client import QdrantClient
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).with_name("rag_database_routing.py"))
QUESTION = "What is the confidential acquisition price?"
SECRET = "The confidential acquisition price is nine million"
NO_DOCUMENTS = ("This question belongs to Financial Information, which has no documents "
                "in this session. Upload documents to that database and ask again.")


def pdf(text: str) -> bytes:
    """A one-page PDF containing one line of text."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return out


class FakeChat(BaseChatModel):
    """Answers from its prompt; as the web agent's model it searches for the question."""
    with_tools: bool = False

    @property
    def _llm_type(self):
        return "fake-chat"

    def bind_tools(self, tools, **kwargs):
        return FakeChat(with_tools=True)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        if not self.with_tools:
            reply = AIMessage(content="FROM DOCUMENTS: " + " | ".join(str(m.content) for m in messages))
        elif isinstance(messages[-1], ToolMessage):
            reply = AIMessage(content="Summary of the web results")
        else:
            reply = AIMessage(content="", tool_calls=[
                {"name": "web_research", "args": {"query": messages[-1].content}, "id": "call-1"}])
        return ChatResult(generations=[ChatGeneration(message=reply)])


class Page:
    """One browser session of the real page."""

    def __init__(self):
        class Cluster(QdrantClient):
            """Every connection the page opens reaches the same in-memory cluster."""
            shared = None

            def __new__(cls, *args, **kwargs):
                if cls.shared is None:
                    cls.shared = super().__new__(cls)
                    QdrantClient.__init__(cls.shared, ":memory:")
                return cls.shared

            def __init__(self, *args, **kwargs):
                pass

        self.cluster = Cluster()
        self.router_reply = "finance"
        self.routed = []
        self.web_queries = []
        page = self

        class Search:
            def text(self, query, **kwargs):
                page.web_queries.append(query)
                return [{"title": "Result", "href": "https://example.org", "body": "Public text"}]

        def route(agent, question, **kwargs):
            page.routed.append(question)
            return SimpleNamespace(status=RunStatus.completed, content=page.router_reply)

        self.patches = [
            patch("qdrant_client.QdrantClient", Cluster),
            patch("langchain_openai.OpenAIEmbeddings",
                  lambda **kwargs: DeterministicFakeEmbedding(size=1536)),
            patch("langchain_openai.ChatOpenAI", lambda **kwargs: FakeChat()),
            patch("agno.agent.Agent.run", route),
            patch("ddgs.DDGS", Search),
        ]
        for item in self.patches:
            item.start()
        self.at = AppTest.from_file(APP, default_timeout=60)
        self.at.run()
        for box, value in zip(self.at.sidebar.text_input,
                              ("openai-key", "https://qdrant.example", "qdrant-key")):
            box.set_value(value)
        self.run()

    def close(self):
        for item in reversed(self.patches):
            item.stop()

    def run(self):
        self.at.run()
        assert not self.at.exception, [e.value for e in self.at.exception]

    def upload(self, tab: int, text: str):
        before = len(self.stored())
        self.at.file_uploader[tab].upload("document.pdf", pdf(text), "application/pdf")
        self.run()
        assert [item.value for item in self.at.error] == []
        assert len(self.stored()) == before + 1 and text in self.stored()

    def question_box(self):
        box, = [item for item in self.at.text_input if item.label == "Enter your question:"]
        return box

    def ask(self, question: str):
        self.question_box().set_value(question)
        button, = [item for item in self.at.button if item.label == "Ask"]
        button.click()
        self.run()

    def delete(self):
        button, = [item for item in self.at.sidebar.button
                   if item.label == "Delete this session's documents"]
        button.click()
        self.run()

    def written(self):
        return [item.value for item in self.at.markdown]

    def answered(self):
        return any(text.startswith("### Answer") for text in self.written())

    def collections(self):
        return [item.name for item in self.cluster.get_collections().collections]

    def stored(self):
        return [point.payload["page_content"].strip()
                for name in self.collections()
                for point in self.cluster.scroll(name, limit=100)[0]]


@pytest.fixture
def page():
    page = Page()
    yield page
    page.close()


def test_fixture_pdf_is_read_by_the_app_loader(tmp_path):
    from langchain_community.document_loaders import PyPDFLoader
    path = tmp_path / "document.pdf"
    path.write_bytes(pdf(SECRET))
    assert [doc.page_content.strip() for doc in PyPDFLoader(str(path)).load()] == [SECRET]


def test_upload_ask_delete_never_sends_the_question_to_web_search(page):
    page.upload(2, SECRET)
    assert len(page.collections()) == 1

    page.ask(QUESTION)
    assert page.routed == [QUESTION]
    assert any(SECRET in text for text in page.written())
    assert page.question_box().value == QUESTION

    page.delete()   # reruns the page with the question still in the box
    assert page.collections() == []
    assert page.web_queries == []
    assert page.routed == [QUESTION]
    assert not page.answered()
    assert page.question_box().value in ("", None)

    page.run()      # a plain rerun asks nothing either
    assert (page.web_queries, page.routed) == ([], [QUESTION])

    page.ask(QUESTION)   # asked again on purpose: the database is empty now
    assert page.routed == [QUESTION, QUESTION]
    assert page.web_queries == []
    assert not page.answered()
    assert NO_DOCUMENTS in [item.value for item in page.at.warning]


def test_question_typed_but_not_submitted_is_not_processed(page):
    page.upload(2, SECRET)
    page.question_box().set_value(QUESTION)
    page.run()
    assert (page.routed, page.web_queries) == ([], [])
    assert not page.answered()


def test_other_reruns_after_an_answer_do_not_ask_again(page):
    page.upload(2, SECRET)
    page.ask(QUESTION)
    page.upload(0, "The widget weighs two kilograms")
    assert len(page.collections()) == 2
    assert page.routed == [QUESTION]
    assert page.web_queries == []


def test_switching_qdrant_destination_empties_the_question_box(page):
    page.upload(2, SECRET)
    page.ask(QUESTION)
    page.at.sidebar.text_input[1].set_value("https://other.example")
    page.run()
    assert page.question_box().value in ("", None)
    assert (page.routed, page.web_queries) == ([QUESTION], [])
    assert not page.answered()


def test_explicit_no_match_still_reaches_web_search(page):
    """Shows the recorder sees web searches: only the router's 'none' gets there."""
    page.upload(2, SECRET)
    page.router_reply = "none"
    page.ask("Who maintains Qdrant?")
    assert len(page.web_queries) == 1 and "Who maintains Qdrant?" in page.web_queries[0]
    assert "### Answer (no matching documents)" in page.written()
    assert any(text.startswith("Web Search Result:") for text in page.written())
