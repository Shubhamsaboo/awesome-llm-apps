"""Offline checks for Streamlit reruns and per-session collections: python -m unittest test_session_reruns."""

import unittest
from unittest.mock import MagicMock, patch

from test_document_upserts import app

QUESTION = "How do I authenticate API requests?"


class SessionState(dict):
    __getattr__ = dict.__getitem__
    __setattr__ = dict.__setitem__


class Session:
    """One browser session: its own state, rerun as often as the test asks."""

    def __init__(self, test, question=QUESTION):
        self.state = SessionState()
        self.question = question
        self.voice = "coral"
        self.initialize = False
        self.result = {"status": "success", "text_response": "Use a bearer token.", "sources": []}
        self.queries = []
        self.collections = []
        self.crawl = MagicMock(return_value=[])
        self.test = test

    async def process_query(self, query, client, embedder, processor, tts, collection_name, key):
        self.queries.append((query, self.state.selected_voice))
        self.collections.append(collection_name)
        return self.result

    def rerun(self):
        st = MagicMock()
        st.session_state = self.state
        st.text_input.side_effect = lambda label, **kw: self.question if label.startswith("What would") else "offline"
        st.selectbox.side_effect = lambda *args, **kw: self.voice
        st.button.side_effect = lambda *args, **kw: self.initialize

        def setup(url, key, collection_name="docs_embeddings"):
            self.collections.append(collection_name)
            return MagicMock(), MagicMock()

        def store(client, embedder, pages, collection_name):
            self.collections.append(collection_name)

        with (
            patch.object(app, "st", st),
            patch.object(app, "process_query", self.process_query),
            patch.object(app, "setup_qdrant_collection", setup),
            patch.object(app, "store_embeddings", store),
            patch.object(app, "crawl_documentation", self.crawl),
            patch.object(app, "setup_agents", return_value=(MagicMock(), MagicMock())),
        ):
            app.run_streamlit()
        self.initialize = False


class RerunTests(unittest.TestCase):
    def ready_session(self):
        session = Session(self)
        session.initialize = True
        session.rerun()
        return session

    def test_rerun_without_a_new_question_or_voice_does_not_answer_again(self):
        session = self.ready_session()
        session.rerun()  # e.g. a click on the download button
        self.assertEqual(session.queries, [(QUESTION, "coral")])

    def test_changed_voice_or_question_is_answered_again(self):
        session = self.ready_session()
        session.voice = "sage"
        session.rerun()
        session.question = "How do I rotate a key?"
        session.rerun()
        self.assertEqual(session.queries, [(QUESTION, "coral"), (QUESTION, "sage"),
                                           ("How do I rotate a key?", "sage")])

    def test_failed_answer_is_tried_again_on_the_next_rerun(self):
        session = self.ready_session()
        session.result = {"status": "error", "error": "provider unavailable"}
        session.voice = "sage"
        session.rerun()
        session.rerun()
        self.assertEqual(len(session.queries), 3)

    def test_initialize_with_new_documentation_drops_the_earlier_answer_and_content(self):
        session = self.ready_session()  # documentation A, question answered
        session.initialize = True  # documentation B, same question
        session.rerun()
        self.assertEqual(session.queries, [(QUESTION, "coral")] * 2)
        # setup, store and answer of each crawl use one collection, and B does not use A's
        first, second = session.collections[:3], session.collections[3:]
        self.assertEqual((len(set(first)), len(set(second)), len(second)), (1, 1, 3))
        self.assertNotEqual(first[0], second[0])

    def test_failed_initialize_does_not_answer_from_the_earlier_documentation(self):
        session = self.ready_session()
        session.crawl.side_effect = RuntimeError("crawl failed")
        session.initialize = True
        session.rerun()
        session.rerun()
        self.assertFalse(session.state.setup_complete)
        self.assertEqual(session.queries, [(QUESTION, "coral")])


class CollectionTests(unittest.TestCase):
    def test_two_sessions_never_share_a_collection(self):
        first, second = Session(self), Session(self)
        for session in (first, second):
            session.initialize = True
            session.rerun()
            # setup, store and the answer of one session all use one collection
            self.assertEqual(len(session.collections), 3)
            self.assertEqual(len(set(session.collections)), 1)
        self.assertNotEqual(first.collections[0], second.collections[0])
        self.assertNotIn("docs_embeddings", first.collections + second.collections)


if __name__ == "__main__":
    unittest.main()
