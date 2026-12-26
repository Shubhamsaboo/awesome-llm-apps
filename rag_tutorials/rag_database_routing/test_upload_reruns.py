"""Offline checks for Streamlit reruns and routing: python -m unittest test_upload_reruns."""

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from langchain_core.documents import Document

import rag_database_routing as app


class SessionState(dict):
    __getattr__ = dict.__getitem__
    __setattr__ = dict.__setitem__


class StopRun(Exception):
    """What st.stop() does: the script run ends there."""


class Upload:
    def __init__(self, name, content):
        self.name = name
        self.content = content

    def getvalue(self):
        return self.content


class Session:
    """One browser session: its own state, rerun once per interaction."""

    def __init__(self):
        self.databases = {name: MagicMock() for name in app.COLLECTIONS}
        self.state = SessionState(databases=self.databases)
        self.uploads = {}
        self.qdrant_url = "https://first.example"
        self.unreadable = set()
        self.connected = True

    def rerun(self):
        st = MagicMock()
        st.stop.side_effect = StopRun
        st.session_state = self.state
        st.text_input.side_effect = lambda label, **kw: (
            "" if "question" in label else self.qdrant_url if "Qdrant URL" in label else "offline")
        st.file_uploader.side_effect = lambda label, key, **kw: self.uploads.get(key)
        st.tabs.return_value = [MagicMock() for _ in app.COLLECTIONS]

        def split(file):
            if file.getvalue() in self.unreadable:
                return []  # process_document shows the error and returns nothing
            return [Document(page_content=file.getvalue().decode())]

        with (
            patch.object(app, "st", st),
            patch.object(app, "initialize_models", return_value=self.connected),
            patch.object(app, "process_document", side_effect=split),
        ):
            app.init_session_state()  # the script calls it on every run
            try:
                app.main()
            except StopRun:
                pass

    def stored(self, name):
        calls = self.databases[name].add_documents.call_args_list
        return [document.page_content for call in calls for document in call.args[0]]


class UploadRerunTests(unittest.TestCase):
    def test_rerun_does_not_add_the_same_documents_again(self):
        session = Session()
        session.uploads["upload_products"] = [Upload("manual.pdf", b"manual")]
        session.rerun()
        session.rerun()  # e.g. the user typed a question
        session.uploads["upload_products"] = [Upload("manual.pdf", b"manual"), Upload("copy.pdf", b"manual"),
                                              Upload("specs.pdf", b"specs")]
        session.rerun()
        self.assertEqual(session.stored("products"), ["manual", "specs"])

    def test_same_file_in_another_database_is_added_there(self):
        session = Session()
        session.uploads["upload_products"] = [Upload("prices.pdf", b"prices")]
        session.rerun()
        session.uploads["upload_finance"] = [Upload("prices.pdf", b"prices")]
        session.rerun()
        self.assertEqual(session.stored("products"), ["prices"])
        self.assertEqual(session.stored("finance"), ["prices"])

    def test_another_qdrant_url_gets_the_documents_too(self):
        session = Session()
        session.uploads["upload_products"] = [Upload("manual.pdf", b"manual")]
        session.rerun()
        session.qdrant_url = "https://second.example"
        session.rerun()
        session.rerun()
        self.assertEqual(session.stored("products"), ["manual", "manual"])

    def test_files_are_not_stored_while_the_new_qdrant_is_unreachable(self):
        session = Session()
        session.uploads["upload_products"] = [Upload("manual.pdf", b"manual")]
        session.rerun()
        session.qdrant_url = "https://second.example"
        session.connected = False  # the databases of the first cluster are still in the session
        session.rerun()
        self.assertEqual(session.stored("products"), ["manual"])
        session.connected = True
        session.rerun()
        self.assertEqual(session.stored("products"), ["manual", "manual"])

    def test_file_that_failed_is_tried_again_and_not_recorded_as_added(self):
        session = Session()
        session.uploads["upload_products"] = [Upload("manual.pdf", b"manual"), Upload("specs.pdf", b"specs")]
        session.unreadable.add(b"specs")
        session.rerun()
        self.assertEqual(session.stored("products"), ["manual"])
        session.unreadable.clear()
        session.rerun()
        self.assertEqual(session.stored("products"), ["manual", "specs"])


class RoutingTests(unittest.TestCase):
    def test_routing_agent_is_built_with_the_installed_agno(self):
        with patch.object(app.st, "session_state", SimpleNamespace(openai_api_key="offline")):
            agent = app.create_routing_agent()
        self.assertIsInstance(agent, app.Agent)

    def test_web_fallback_always_returns_an_answer(self):
        llm = MagicMock()
        llm.invoke.return_value.content = "plain answer"
        agent = MagicMock()
        agent.invoke.return_value = {}  # no "messages" key
        with (
            patch.object(app, "st", MagicMock(session_state=SimpleNamespace(llm=llm))),
            patch.object(app, "create_fallback_agent", return_value=agent),
        ):
            answer, documents = app._handle_web_fallback("What changed?")
        self.assertIn("plain answer", answer)
        self.assertEqual(documents, [])


if __name__ == "__main__":
    unittest.main()
