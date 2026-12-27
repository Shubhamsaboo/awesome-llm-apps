"""Two browser sessions sharing one Qdrant cluster must not share documents.

Offline: python -m unittest test_session_isolation. Qdrant runs in memory and is
shared by both sessions, exactly as a shared cluster is; embeddings are
deterministic local vectors. The app's own collection and routing code runs.
"""

import io
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from langchain_core.documents import Document
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.language_models.fake import FakeListLLM
from qdrant_client import QdrantClient

import rag_database_routing as app


class State(dict):
    """Streamlit session state: one per browser session, kept across reruns."""
    __setattr__ = dict.__setitem__

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name) from None


class EchoPromptLLM(FakeListLLM):
    def _call(self, prompt, stop=None, run_manager=None, **kwargs):
        return prompt


class Session:
    """One browser session of the app, talking to the shared cluster."""

    def __init__(self, cluster, test):
        self.cluster, self.test = cluster, test
        self.state = State(openai_api_key="openai", qdrant_url="https://shared.example",
                           qdrant_api_key="qdrant")
        self.files = {}
        self.question = ""
        self.delete_clicked = False
        self.answers = []
        self.llm_route = ""

    def patches(self, st):
        return [
            patch.object(app, "st", st),
            patch.object(app, "QdrantClient", lambda **kwargs: self.cluster),
            patch.object(app, "OpenAIEmbeddings",
                         lambda **kwargs: DeterministicFakeEmbedding(size=app.VECTOR_SIZE)),
            patch.object(app, "ChatOpenAI", lambda **kwargs: EchoPromptLLM(responses=[])),
            patch.object(app, "process_document", lambda file: [
                Document(page_content=line) for line in file.getvalue().decode().splitlines()
            ]),
            patch.object(app, "create_routing_agent", lambda: SimpleNamespace(
                run=lambda question: SimpleNamespace(content=self.llm_route))),
            patch.object(app, "_handle_web_fallback", lambda question: ("WEB FALLBACK", [])),
        ]

    def streamlit(self):
        st = MagicMock()
        st.session_state = self.state
        st.sidebar.__enter__.return_value = st.sidebar
        labels = {"Enter OpenAI API Key:": "openai_api_key", "Enter Qdrant URL:": "qdrant_url",
                  "Enter Qdrant API Key:": "qdrant_api_key"}

        def text_input(label, **kwargs):
            return self.question if label == "Enter your question:" else self.state[labels[label]]

        def file_uploader(label, *, key, **kwargs):
            self.uploader_keys.append(key)
            database = key.split("_")[1]
            return [SimpleNamespace(getvalue=lambda data=data: data)
                    for data in self.files.get(database, [])]

        st.text_input.side_effect = text_input
        st.file_uploader.side_effect = file_uploader
        st.button.side_effect = lambda label, **kwargs: self.delete_clicked
        st.tabs.side_effect = lambda names: [MagicMock() for _ in names]
        st.stop.side_effect = AssertionError("the app stopped")
        st.write.side_effect = self.answers.append
        return st

    def run(self, call):
        """Run app code as this session."""
        st = self.streamlit()
        patches = self.patches(st)
        for item in patches:
            item.start()
        try:
            if "collection_namespace" not in self.state:
                app.init_session_state()
            return call()
        finally:
            for item in reversed(patches):
                item.stop()

    def rerun(self):
        """One full Streamlit script run of the page."""
        self.uploader_keys, self.answers = [], []
        self.run(app.main)
        self.delete_clicked = False
        return self.answers

    def upload(self, database, *lines):
        self.files.setdefault(database, []).append("\n".join(lines).encode())
        self.rerun()

    def ask(self, question):
        self.question = question
        answer = self.rerun()[-1]
        self.question = ""
        return answer

    def collections(self):
        return {name for name in self.all_collections()
                if name.endswith(self.state.collection_namespace)}

    def all_collections(self):
        return {collection.name for collection in self.cluster.get_collections().collections}

    def stored(self):
        """Every chunk held in this session's collections."""
        texts = []
        for name in sorted(self.collections()):
            points, _ = self.cluster.scroll(name, limit=100, with_payload=True)
            texts += [point.payload["page_content"] for point in points]
        return sorted(texts)


class SessionIsolationTests(unittest.TestCase):
    def setUp(self):
        self.cluster = QdrantClient(":memory:")
        self.addCleanup(self.cluster.close)
        self.alice = Session(self.cluster, self)
        self.bob = Session(self.cluster, self)

    def test_sessions_use_different_collection_names(self):
        self.alice.upload("products", "Alice widget price is 40 dollars")
        self.bob.upload("products", "Bob gadget price is 90 dollars")
        names = [session.run(lambda: {kind: app.session_collection_name(kind)
                                      for kind in app.COLLECTIONS})
                 for session in (self.alice, self.bob)]
        self.assertFalse(set(names[0].values()) & set(names[1].values()))
        self.assertEqual(len(set(names[0].values())), 3)
        self.assertEqual(self.alice.collections(), {names[0]["products"]})
        self.assertEqual(self.bob.collections(), {names[1]["products"]})
        for name in self.cluster.get_collections().collections:
            self.assertNotIn(name.name, {config.collection_name
                                         for config in app.COLLECTIONS.values()})

    def test_namespace_is_random_and_stable_across_reruns(self):
        self.alice.rerun()
        namespace = self.alice.state.collection_namespace
        self.assertRegex(namespace, "^[0-9a-f]{32}$")
        self.alice.rerun()
        self.assertEqual(self.alice.state.collection_namespace, namespace)
        self.bob.rerun()
        self.assertNotEqual(self.bob.state.collection_namespace, namespace)

    def test_identical_question_retrieves_only_the_sessions_own_document(self):
        question = "What does the widget cost?"
        self.alice.upload("products", question, "Alice confidential price list")
        self.bob.upload("products", question, "Bob public brochure")

        alice_answer = self.alice.ask(question)
        bob_answer = self.bob.ask(question)
        self.assertIn("Alice confidential price list", alice_answer)
        self.assertNotIn("Bob public brochure", alice_answer)
        self.assertIn("Bob public brochure", bob_answer)
        self.assertNotIn("Alice confidential price list", bob_answer)

    def test_session_without_documents_cannot_reach_another_sessions_upload(self):
        question = "What does the widget cost?"
        self.alice.upload("products", question, "Alice confidential price list")
        for route in ("", "products", "finance"):
            with self.subTest(llm_route=route):
                self.bob.llm_route = route
                self.assertEqual(self.bob.ask(question), "WEB FALLBACK")
        self.assertEqual(self.bob.stored(), [])
        self.assertEqual(self.bob.collections(), set())

    def test_same_file_uploaded_by_two_sessions_is_stored_once_for_each(self):
        for session in (self.alice, self.bob):
            session.upload("support", "Reset the router", "Hold the button for ten seconds")
            session.rerun()  # the uploader still holds the file on later reruns
        for session in (self.alice, self.bob):
            self.assertEqual(session.stored(),
                             ["Hold the button for ten seconds", "Reset the router"])
        self.assertEqual(len(self.alice.all_collections()), 2)

    def test_documents_stay_in_the_database_they_were_uploaded_to(self):
        self.alice.upload("products", "The widget weighs two kilograms")
        self.alice.upload("finance", "Revenue grew eleven percent")
        answer = self.alice.ask("Revenue grew eleven percent")
        self.assertIn("Revenue grew eleven percent", answer)
        self.assertNotIn("two kilograms", answer)
        self.assertEqual(len(self.alice.collections()), 2)

    def test_llm_route_is_used_only_for_a_database_this_session_filled(self):
        self.alice.upload("finance", "Revenue grew eleven percent")
        self.alice.llm_route = "finance"
        self.assertIn("Revenue grew eleven percent", self.alice.ask("How did sales do?"))
        self.alice.llm_route = "support"
        self.assertEqual(self.alice.ask("How did sales do?"), "WEB FALLBACK")

    def test_visiting_or_asking_creates_no_collections(self):
        self.alice.rerun()
        self.alice.ask("Anything stored?")
        self.assertEqual(self.alice.all_collections(), set())

    def test_documents_survive_reruns_and_a_new_qdrant_client(self):
        self.alice.upload("products", "The widget weighs two kilograms")
        self.alice.rerun()
        self.alice.state.databases = {}  # as after the app reconnects
        self.assertIn("two kilograms", self.alice.ask("The widget weighs two kilograms"))
        self.assertEqual(self.alice.stored(), ["The widget weighs two kilograms"])

    def test_deleting_removes_only_this_sessions_documents(self):
        self.alice.upload("products", "Alice confidential price list")
        self.alice.upload("finance", "Alice revenue")
        self.bob.upload("products", "Bob public brochure")
        old_namespace = self.alice.state.collection_namespace
        old_keys = list(self.alice.uploader_keys)

        self.alice.delete_clicked = True
        self.alice.files = {}  # a new uploader key gives the session empty upload widgets
        self.alice.rerun()

        self.assertNotEqual(self.alice.state.collection_namespace, old_namespace)
        self.assertFalse(set(self.alice.uploader_keys) & set(old_keys))
        self.assertEqual(self.alice.all_collections(), self.bob.collections())
        self.assertEqual(self.bob.stored(), ["Bob public brochure"])
        self.assertEqual(self.alice.ask("Alice confidential price list"), "WEB FALLBACK")
        self.assertIn("Bob public brochure", self.bob.ask("Bob public brochure"))

    def test_same_file_can_be_uploaded_again_after_deleting(self):
        self.alice.upload("products", "The widget weighs two kilograms")
        self.alice.delete_clicked = True
        self.alice.files = {}
        self.alice.rerun()
        self.assertEqual(self.alice.stored(), [])
        self.alice.upload("products", "The widget weighs two kilograms")
        self.assertEqual(self.alice.stored(), ["The widget weighs two kilograms"])

    def test_failed_delete_keeps_the_session_pointing_at_its_documents(self):
        self.alice.upload("products", "The widget weighs two kilograms")
        namespace = self.alice.state.collection_namespace
        self.alice.delete_clicked = True
        with patch.object(self.cluster, "delete_collection",
                          side_effect=ConnectionError("cluster unreachable")):
            self.alice.rerun()
        self.assertEqual(self.alice.state.collection_namespace, namespace)
        self.assertEqual(self.alice.stored(), ["The widget weighs two kilograms"])
        self.assertIn("two kilograms", self.alice.ask("The widget weighs two kilograms"))

    def test_deleting_with_no_documents_is_harmless(self):
        self.bob.upload("products", "Bob public brochure")
        self.alice.delete_clicked = True
        self.alice.rerun()
        self.assertEqual(self.bob.stored(), ["Bob public brochure"])


if __name__ == "__main__":
    unittest.main()
