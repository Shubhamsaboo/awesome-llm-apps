"""Offline unit tests: no API keys or network required.

Heavy dependencies (gradio, langchain, faiss) are stubbed before importing
the app so the pure helpers can be tested anywhere.
"""

import sys
import types


def _stub(name: str, **attrs: object) -> types.ModuleType:
    module = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(module, key, value)
    sys.modules[name] = module
    return module


class _Doc:
    def __init__(self, page_content: str, metadata: dict | None = None):
        self.page_content = page_content
        self.metadata = metadata or {}


class _Splitter:
    def __init__(self, **kwargs: object):
        self.kwargs = kwargs

    def split_documents(self, docs: list) -> list:
        return docs


class _Prompt:
    @classmethod
    def from_template(cls, template: str) -> "_Prompt":
        return cls()

    def __or__(self, other: object) -> object:
        return other


_stub("gradio")
_stub("dotenv", load_dotenv=lambda: None)
_stub("langchain_community")
_stub("langchain_community.document_loaders", PyPDFLoader=object)
_stub("langchain_community.embeddings", HuggingFaceEmbeddings=object)
_stub("langchain_community.vectorstores", FAISS=object)
_stub("langchain_core")
_stub("langchain_core.documents", Document=_Doc)
_stub("langchain_core.output_parsers", StrOutputParser=object)
_stub("langchain_core.prompts", ChatPromptTemplate=_Prompt)
_stub("langchain_openai", ChatOpenAI=object)
_stub("langchain_text_splitters", RecursiveCharacterTextSplitter=_Splitter)

sys.path.insert(0, str(__file__).rsplit("/tests/", 1)[0])

import app  # noqa: E402


def _chunk(source: str, page: int, text: str) -> _Doc:
    return _Doc(text, {"source_file": source, "page_number": page})


def test_format_context_includes_citation_headers() -> None:
    context = app.format_context(
        [_chunk("notes.pdf", 3, "Alpha"), _chunk("paper.pdf", 1, "Beta")]
    )
    assert "[notes.pdf, p. 3]" in context
    assert "[paper.pdf, p. 1]" in context
    assert "Alpha" in context and "Beta" in context


def test_format_citations_deduplicates_sources() -> None:
    citations = app.format_citations(
        [_chunk("a.pdf", 2, "x"), _chunk("a.pdf", 2, "y"), _chunk("b.pdf", 5, "z")]
    )
    assert citations.count("a.pdf (page 2)") == 1
    assert "b.pdf (page 5)" in citations


def test_format_citations_empty() -> None:
    assert app.format_citations([]) == ""


def test_answer_without_index_prompts_to_upload() -> None:
    assert "Build Index" in app.answer_question("What is this?", None)


def test_build_index_without_files() -> None:
    corpus, status = app.build_index(None)
    assert corpus is None
    assert "upload" in status.lower()
