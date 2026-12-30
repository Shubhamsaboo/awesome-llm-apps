"""PDF replacement and collection resets against a real in-memory Qdrant collection."""

import hashlib
import io
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from langchain_core.documents import Document
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams
from streamlit.testing.v1 import AppTest


APP = Path(__file__).with_name("qwen_local_rag_agent.py")
COLLECTION = "test-qwen-r1"
OLD = "Revenue fell 4 percent in the third quarter."
NEW = "Revenue rose 4 percent in the third quarter."
URL = "https://example.com/first"


def pdf_bytes(text):
    """A one-page PDF small enough to sit entirely in a file write buffer."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n%s\nendobj\n" % (number, body))
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for offset in offsets:
        out.write(b"%010d 00000 n \n" % offset)
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref))
    return out.getvalue()


def upload(name, text):
    data = pdf_bytes(text)
    return SimpleNamespace(name=name, getvalue=lambda: data)


class WordEmbedder:
    """Deterministic 1024-dimension vectors, so similar sentences score as similar."""

    calls = 0

    def __init__(self, **kwargs):
        pass

    def get_embedding(self, text):
        type(self).calls += 1
        vector = [0.0] * 1024
        for word in text.lower().split():
            vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % 1024] += 1.0
        return vector


class PdfVersionTests(unittest.TestCase):
    def setUp(self):
        self.client = QdrantClient(":memory:")
        self.addCleanup(self.client.close)
        self.uploads = []
        self.agent = Mock()
        self.agent.run.return_value = SimpleNamespace(content="Answer")
        WordEmbedder.calls = 0
        self.staging = tempfile.TemporaryDirectory()
        self.addCleanup(self.staging.cleanup)
        named_file = tempfile.NamedTemporaryFile

        def staged_file(*args, **kwargs):
            kwargs.setdefault("dir", self.staging.name)
            return named_file(*args, **kwargs)

        client = self.client

        class SharedClient(QdrantClient):
            """Stands in for the Docker client. The app also uses the class in a type hint."""

            def __new__(cls, *args, **kwargs):
                return client

        web_page = Document(page_content="Web page about guidance.", metadata={})
        for target, replacement in {
            "qdrant_client.QdrantClient": SharedClient,
            "agno.knowledge.embedder.ollama.OllamaEmbedder": WordEmbedder,
            "agno.agent.Agent": Mock(return_value=self.agent),
            "streamlit.file_uploader": Mock(side_effect=lambda *a, **k: self.uploads),
            "langchain_community.document_loaders.WebBaseLoader": Mock(
                return_value=SimpleNamespace(load=lambda: [web_page])
            ),
        }.items():
            patcher = patch(target, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)
        staging = patch.object(tempfile, "NamedTemporaryFile", side_effect=staged_file)
        staging.start()
        self.addCleanup(staging.stop)

    def app(self, *uploads):
        self.uploads = list(uploads)
        app = AppTest.from_file(str(APP), default_timeout=30).run()
        self.assertEqual(len(app.exception), 0)
        return app

    def rerun(self, app, *uploads):
        self.uploads = list(uploads)
        app.run()
        self.assertEqual(len(app.exception), 0)
        return app

    def stored(self):
        if not self.client.collection_exists(COLLECTION):
            return []
        points, _ = self.client.scroll(COLLECTION, limit=100, with_payload=True)
        return sorted(
            (p.payload["metadata"].get("file_name") or p.payload["metadata"].get("url"), p.payload["page_content"])
            for p in points
        )

    def errors(self, app):
        return [e.value for e in app.error]

    def test_small_pdf_is_read_after_the_staged_file_is_closed(self):
        app = self.app(upload("report.pdf", OLD))
        self.assertEqual(self.errors(app), [])
        self.assertEqual(self.stored(), [("report.pdf", OLD)])
        self.assertEqual(list(Path(self.staging.name).iterdir()), [])

    def test_new_version_of_a_file_replaces_its_old_chunks(self):
        app = self.app(upload("report.pdf", OLD))
        self.rerun(app, upload("report.pdf", NEW))
        self.assertEqual(self.stored(), [("report.pdf", NEW)])
        self.assertEqual(app.session_state.processed_documents, ["report.pdf"])

        app.chat_input[0].set_value("Revenue 4 percent in the third quarter.").run()
        self.assertEqual(len(app.exception), 0)
        prompt = self.agent.run.call_args.args[0]
        self.assertIn(NEW, prompt)
        self.assertNotIn(OLD, prompt)

    def test_both_versions_left_in_the_uploader_do_not_swap_on_each_rerun(self):
        app = self.app(upload("report.pdf", OLD))
        both = [upload("report.pdf", OLD), upload("report.pdf", NEW)]
        self.rerun(app, *both)
        self.assertEqual(self.stored(), [("report.pdf", NEW)])
        embedded = WordEmbedder.calls
        for _ in range(3):
            self.rerun(app, *both)
            self.assertEqual(self.stored(), [("report.pdf", NEW)])
        self.assertEqual(WordEmbedder.calls, embedded)
        # Removing the newer upload makes the older one current again.
        self.rerun(app, upload("report.pdf", OLD))
        self.assertEqual(self.stored(), [("report.pdf", OLD)])

    def test_renamed_copy_is_stored_once_and_survives_a_replacement(self):
        app = self.app(upload("report.pdf", OLD))
        self.rerun(app, upload("report.pdf", OLD), upload("copy.pdf", OLD))
        self.assertEqual(self.stored(), [("report.pdf", OLD)])
        uploads = [upload("report.pdf", OLD), upload("copy.pdf", OLD), upload("report.pdf", NEW)]
        self.rerun(app, *uploads)
        expected = [("copy.pdf", OLD), ("report.pdf", NEW)]
        self.assertEqual(self.stored(), expected)
        embedded = WordEmbedder.calls
        self.rerun(app, *uploads)
        self.assertEqual(self.stored(), expected)
        self.assertEqual(WordEmbedder.calls, embedded)

    def test_replacement_already_stored_under_another_name_removes_the_old_text(self):
        app = self.app(upload("report.pdf", OLD), upload("copy.pdf", NEW))
        self.rerun(app, upload("report.pdf", NEW), upload("copy.pdf", NEW))
        self.assertEqual([text for _, text in self.stored()], [NEW])
        embedded = WordEmbedder.calls
        self.rerun(app, upload("report.pdf", NEW), upload("copy.pdf", NEW))
        self.assertEqual(WordEmbedder.calls, embedded)

    def test_failed_upload_of_new_version_keeps_the_old_one(self):
        app = self.app(upload("report.pdf", OLD))
        with patch.object(self.client, "upsert", side_effect=RuntimeError("Qdrant write failed")):
            self.rerun(app, upload("report.pdf", NEW))
        self.assertTrue(any("Qdrant write failed" in e for e in self.errors(app)))
        self.assertEqual(self.stored(), [("report.pdf", OLD)])
        self.assertEqual(len(app.session_state.processed_file_hashes), 1)
        self.rerun(app, upload("report.pdf", NEW))
        self.assertEqual(self.stored(), [("report.pdf", NEW)])

    def test_failed_cleanup_is_retried_without_duplicating_the_new_version(self):
        app = self.app(upload("report.pdf", OLD))
        with patch.object(self.client, "delete", side_effect=RuntimeError("Qdrant delete failed")):
            self.rerun(app, upload("report.pdf", NEW))
        self.assertTrue(any("previous version of report.pdf" in e for e in self.errors(app)))
        self.assertEqual(self.stored(), [("report.pdf", OLD), ("report.pdf", NEW)])
        self.assertEqual(len(app.session_state.processed_file_hashes), 1)
        self.rerun(app, upload("report.pdf", NEW))
        self.assertEqual(self.errors(app), [])
        self.assertEqual(self.stored(), [("report.pdf", NEW)])
        self.assertEqual(len(app.session_state.processed_file_hashes), 2)

    def test_chunks_stored_before_hashes_existed_are_replaced_too(self):
        self.client.create_collection(COLLECTION, vectors_config=VectorParams(size=1024, distance=Distance.COSINE))
        legacy = {"page_content": OLD, "metadata": {"source_type": "pdf", "file_name": "report.pdf"}}
        other = {"page_content": "Kept", "metadata": {"source_type": "pdf", "file_name": "other.pdf"}}
        self.client.upsert(COLLECTION, points=[
            PointStruct(id=1, vector=WordEmbedder().get_embedding(OLD), payload=legacy),
            PointStruct(id=2, vector=WordEmbedder().get_embedding("Kept"), payload=other),
        ])
        self.app(upload("report.pdf", NEW))
        self.assertEqual(self.stored(), [("other.pdf", "Kept"), ("report.pdf", NEW)])

    def test_reupload_in_a_new_session_does_not_duplicate_chunks(self):
        self.app(upload("report.pdf", OLD))
        self.app(upload("report.pdf", OLD))
        self.assertEqual(self.stored(), [("report.pdf", OLD)])

    def test_deleted_collection_is_rebuilt_even_under_a_new_file_name(self):
        app = self.app(upload("report.pdf", OLD))
        self.client.delete_collection(COLLECTION)
        self.rerun(app, upload("renamed.pdf", OLD))
        self.assertEqual(self.stored(), [("renamed.pdf", OLD)])
        self.assertEqual(app.session_state.processed_documents, ["renamed.pdf"])
        self.assertEqual(len(app.session_state.processed_file_hashes), 1)

    def test_deleted_collection_clears_the_session_before_a_question(self):
        app = self.app(upload("report.pdf", OLD))
        self.client.delete_collection(COLLECTION)
        self.uploads = []
        app.chat_input[0].set_value("Revenue 4 percent in the third quarter.").run()
        self.assertEqual(len(app.exception), 0)
        self.assertIsNone(app.session_state.vector_store)
        self.assertEqual(app.session_state.processed_documents, [])
        self.assertEqual(app.session_state.processed_file_hashes, set())
        self.assertTrue(any("no longer exists" in w.value for w in app.warning))

    def test_recreated_empty_collection_is_filled_again(self):
        app = self.app(upload("report.pdf", OLD))
        self.client.delete_collection(COLLECTION)
        self.client.create_collection(COLLECTION, vectors_config=VectorParams(size=1024, distance=Distance.COSINE))
        self.rerun(app, upload("report.pdf", OLD))
        self.assertEqual(self.stored(), [("report.pdf", OLD)])
        self.assertEqual(app.session_state.processed_documents, ["report.pdf"])

    def test_url_is_scraped_again_after_the_collection_is_recreated(self):
        app = self.app()
        url_input = next(x for x in app.text_input if x.label == "Enter URL to scrape")
        url_input.input(URL).run()
        self.assertEqual(self.stored(), [(URL, "Web page about guidance.")])
        app.run()
        self.assertEqual(len(self.stored()), 1)
        self.client.delete_collection(COLLECTION)
        self.client.create_collection(COLLECTION, vectors_config=VectorParams(size=1024, distance=Distance.COSINE))
        app.run()
        self.assertEqual(len(app.exception), 0)
        self.assertEqual(self.stored(), [(URL, "Web page about guidance.")])
        self.assertEqual(app.session_state.processed_documents, [URL])

    def test_unreachable_qdrant_does_not_discard_the_session_record(self):
        app = self.app(upload("report.pdf", OLD))
        embedded = WordEmbedder.calls
        with patch.object(self.client, "collection_exists", side_effect=ConnectionError("offline")):
            self.rerun(app, upload("report.pdf", OLD))
        self.assertEqual(WordEmbedder.calls, embedded)
        self.assertEqual(app.session_state.processed_documents, ["report.pdf"])
        self.assertEqual(len(app.session_state.processed_file_hashes), 1)


if __name__ == "__main__":
    unittest.main()
