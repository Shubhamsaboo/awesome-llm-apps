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


class Stopped(Exception):
    """st.stop(): Streamlit ends the script run here."""


class Session:
    """One browser session of the app. `clusters` maps a Qdrant URL to its cluster."""

    def __init__(self, clusters, test):
        self.clusters, self.test = clusters, test
        self.cluster = clusters["https://shared.example"]
        self.state = State()
        self.typed = {"openai_api_key": "openai", "qdrant_url": "https://shared.example",
                      "qdrant_api_key": "qdrant"}
        self.files = {}          # uploader widget key -> files it holds
        self.uploader_keys = {}  # database -> widget key in the latest run
        self.questions = {}       # question widget key -> text it holds
        self.question_key = None  # key of the question widget in the latest run
        self.submitting = False   # whether the Ask button was pressed for this run
        self.routed = []          # questions the LLM router received
        self.web_questions = []   # questions that reached the web fallback
        self.delete_clicked = False
        self.answers = []
        self.llm_route = ""
        self.stopped = False

    def connect(self, url, api_key):
        if url not in self.clusters:
            raise ConnectionError(f"cannot reach {url}")
        return self.clusters[url]

    def patches(self, st):
        return [
            patch.object(app, "st", st),
            patch.object(app, "QdrantClient", self.connect),
            patch.object(app, "OpenAIEmbeddings",
                         lambda **kwargs: DeterministicFakeEmbedding(size=app.VECTOR_SIZE)),
            patch.object(app, "ChatOpenAI", lambda **kwargs: EchoPromptLLM(responses=[])),
            patch.object(app, "process_document", lambda file: [
                Document(page_content=line) for line in file.getvalue().decode().splitlines()
            ]),
            patch.object(app, "create_routing_agent", lambda: SimpleNamespace(run=self.route)),
            patch.object(app, "_handle_web_fallback", self.web_fallback),
        ]

    def route(self, question):
        self.routed.append(question)
        return SimpleNamespace(content=self.llm_route)

    def web_fallback(self, question):
        self.web_questions.append(question)
        return "WEB FALLBACK", []

    def streamlit(self):
        st = MagicMock()
        st.session_state = self.state
        st.sidebar.__enter__.return_value = st.sidebar
        labels = {"Enter OpenAI API Key:": "openai_api_key", "Enter Qdrant URL:": "qdrant_url",
                  "Enter Qdrant API Key:": "qdrant_api_key"}

        def text_input(label, **kwargs):
            # A text input shows what the user last typed into it. The question
            # box keeps its text for as long as its key stays the same.
            if label == "Enter your question:":
                self.question_key = kwargs["key"]
                return self.questions.get(self.question_key, "")
            return self.typed[labels[label]]

        def file_uploader(label, *, key, **kwargs):
            # An upload widget keeps its files for as long as its key stays the same.
            self.uploader_keys[key.split("_")[1]] = key
            return [SimpleNamespace(getvalue=lambda data=data: data)
                    for data in self.files.get(key, [])]

        def stop():
            raise Stopped()

        st.text_input.side_effect = text_input
        st.file_uploader.side_effect = file_uploader
        st.button.side_effect = lambda label, **kwargs: self.delete_clicked
        # True only in the run started by pressing the form's button.
        st.form_submit_button.side_effect = lambda label, **kwargs: self.submitting
        st.tabs.side_effect = lambda names: [MagicMock() for _ in names]
        st.stop.side_effect = stop
        st.write.side_effect = self.answers.append
        self.ui = st
        return st

    def run(self, call):
        """Run app code as this session."""
        st = self.streamlit()
        patches = self.patches(st)
        for item in patches:
            item.start()
        try:
            if "collection_namespaces" not in self.state:
                app.init_session_state()
            return call()
        finally:
            for item in reversed(patches):
                item.stop()

    def rerun(self):
        """One full Streamlit script run of the page."""
        self.uploader_keys, self.answers, self.stopped = {}, [], False
        self.question_key = None
        try:
            self.run(app.main)
        except Stopped:
            self.stopped = True
        self.delete_clicked = False
        return self.answers

    def type(self, **values):
        self.typed.update(values)
        return self.rerun()

    def choose_files(self, database, *files):
        """Pick files in a database's upload widget; they stay there on later reruns."""
        if database not in self.uploader_keys:
            self.rerun()
        self.files.setdefault(self.uploader_keys[database], []).extend(
            "\n".join(lines).encode() for lines in files)

    def upload(self, database, *lines):
        self.choose_files(database, lines)
        self.rerun()

    def delete(self):
        self.delete_clicked = True
        self.rerun()

    def submit(self, question):
        """Type a question and press Ask. The text stays in the box afterwards."""
        if self.question_key is None:
            self.rerun()
        self.questions[self.question_key] = question
        self.submitting = True
        try:
            return self.rerun()
        finally:
            self.submitting = False

    def ask(self, question):
        return self.submit(question)[-1]

    def question_box(self):
        """Text in the question box as of the latest run."""
        return self.questions.get(self.question_key, "")

    def warnings(self):
        return [call.args[0] for call in self.ui.warning.call_args_list]

    def namespace(self):
        return self.run(app.session_namespace)

    def errors(self):
        return [call.args[0] for call in self.ui.error.call_args_list]

    def collections(self, cluster=None):
        return {name for name in self.all_collections(cluster)
                if name.rsplit("_", 1)[1] in self.state.collection_namespaces.values()}

    def all_collections(self, cluster=None):
        cluster = cluster or self.cluster
        return {collection.name for collection in cluster.get_collections().collections}

    def stored(self, cluster=None):
        """Every chunk held in this session's collections."""
        cluster = cluster or self.cluster
        texts = []
        for name in sorted(self.collections(cluster)):
            points, _ = cluster.scroll(name, limit=1000, with_payload=True)
            texts += [point.payload["page_content"] for point in points]
        return sorted(texts)


def assert_asks_for_upload(test, session, question, database):
    """The router chose a database without documents: no answer and no web search."""
    asked_web = len(session.web_questions)
    written = session.submit(question)
    test.assertEqual(len(session.web_questions), asked_web)
    test.assertNotIn("WEB FALLBACK", written)
    test.assertFalse(any(str(line).startswith("### Answer") for line in written))
    test.assertIn(
        f"This question belongs to {app.COLLECTIONS[database].name}, which has no documents "
        "in this session. Upload documents to that database and ask again.",
        session.warnings())


class SessionIsolationTests(unittest.TestCase):
    def setUp(self):
        self.cluster = QdrantClient(":memory:")
        self.second_cluster = QdrantClient(":memory:")
        self.addCleanup(self.cluster.close)
        self.addCleanup(self.second_cluster.close)
        clusters = {"https://shared.example": self.cluster,
                    "https://second.example": self.second_cluster}
        self.alice = Session(clusters, self)
        self.bob = Session(clusters, self)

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
        namespace = self.alice.namespace()
        self.assertRegex(namespace, "^[0-9a-f]{32}$")
        self.alice.rerun()
        self.assertEqual(self.alice.namespace(), namespace)
        self.bob.rerun()
        self.assertNotEqual(self.bob.namespace(), namespace)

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
        self.assertEqual(self.bob.ask(question), "WEB FALLBACK")   # the router finds no match
        for route in ("products", "finance"):
            with self.subTest(llm_route=route):
                self.bob.llm_route = route
                assert_asks_for_upload(self, self.bob, question, route)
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
        assert_asks_for_upload(self, self.alice, "How did sales do?", "support")

    def test_unusable_router_reply_shows_an_error_and_no_fallback_answer(self):
        self.alice.upload("finance", "Revenue grew eleven percent")
        self.alice.llm_route = "ask the web instead"
        written = self.alice.submit("How did sales do?")
        self.assertEqual(self.alice.web_questions, [])
        self.assertNotIn("WEB FALLBACK", written)
        self.assertFalse(any(str(line).startswith("### Answer") for line in written))
        self.assertTrue(any("Routing failed" in error for error in self.alice.errors()))

    def test_deleting_documents_does_not_ask_the_previous_question_again(self):
        question = "What is the confidential acquisition price?"
        self.alice.upload("finance", "The confidential acquisition price is nine million")
        self.alice.llm_route = "finance"
        self.assertIn("nine million", self.alice.ask(question))
        self.assertEqual(self.alice.question_box(), question)
        routed = list(self.alice.routed)

        self.alice.delete()   # a rerun with the question still on the page

        self.assertEqual(self.alice.web_questions, [])
        self.assertEqual(self.alice.routed, routed)
        self.assertFalse(any(str(line).startswith("### Answer") for line in self.alice.answers))
        self.assertEqual(self.alice.question_box(), "")
        # Later reruns, with or without other widgets changing, do not ask it either.
        self.alice.rerun()
        self.alice.upload("products", "The widget weighs two kilograms")
        self.assertEqual(self.alice.web_questions, [])
        self.assertEqual(self.alice.routed, routed)

    def test_asking_again_after_deleting_does_not_reach_web_search(self):
        question = "What is the confidential acquisition price?"
        self.alice.upload("finance", "The confidential acquisition price is nine million")
        self.alice.llm_route = "finance"
        self.alice.ask(question)
        self.alice.delete()
        assert_asks_for_upload(self, self.alice, question, "finance")
        self.assertEqual(self.alice.web_questions, [])

    def test_question_is_processed_only_in_the_run_that_submits_it(self):
        self.alice.upload("finance", "Revenue grew eleven percent")
        self.alice.rerun()
        self.alice.questions[self.alice.question_key] = "Revenue grew eleven percent"
        self.assertFalse(any(str(line).startswith("### Answer") for line in self.alice.rerun()))
        self.assertIn("eleven percent", self.alice.ask("Revenue grew eleven percent"))
        self.assertFalse(any(str(line).startswith("### Answer") for line in self.alice.rerun()))
        self.assertEqual(self.alice.web_questions, [])

    def test_blank_question_is_not_processed(self):
        for blank in ("", "   "):
            self.assertFalse(any(str(line).startswith("### Answer")
                                 for line in self.alice.submit(blank)))
        self.assertEqual((self.alice.routed, self.alice.web_questions), ([], []))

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
        old_namespace = self.alice.namespace()
        old_keys = set(self.alice.uploader_keys.values())

        self.alice.delete()

        self.assertNotEqual(self.alice.namespace(), old_namespace)
        # New widget keys: the deleted files are not uploaded again on the next rerun.
        self.assertFalse(set(self.alice.uploader_keys.values()) & old_keys)
        self.alice.rerun()
        self.assertEqual(self.alice.all_collections(), self.bob.collections())
        self.assertEqual(self.bob.stored(), ["Bob public brochure"])
        self.assertEqual(self.alice.ask("Alice confidential price list"), "WEB FALLBACK")
        self.assertIn("Bob public brochure", self.bob.ask("Bob public brochure"))

    def test_same_file_can_be_uploaded_again_after_deleting(self):
        self.alice.upload("products", "The widget weighs two kilograms")
        self.alice.delete()
        self.alice.rerun()
        self.assertEqual(self.alice.stored(), [])
        self.alice.upload("products", "The widget weighs two kilograms")
        self.assertEqual(self.alice.stored(), ["The widget weighs two kilograms"])

    def test_failed_delete_keeps_the_session_pointing_at_its_documents(self):
        self.alice.upload("products", "The widget weighs two kilograms")
        namespace = self.alice.namespace()
        with patch.object(self.cluster, "delete_collection",
                          side_effect=ConnectionError("cluster unreachable")):
            self.alice.delete()
        self.assertEqual(self.alice.namespace(), namespace)
        self.assertEqual(self.alice.stored(), ["The widget weighs two kilograms"])
        self.assertIn("two kilograms", self.alice.ask("The widget weighs two kilograms"))

    def test_deleting_with_no_documents_is_harmless(self):
        self.bob.upload("products", "Bob public brochure")
        self.alice.delete()
        self.assertEqual(self.bob.stored(), ["Bob public brochure"])


class CredentialAndDestinationTests(unittest.TestCase):
    def setUp(self):
        self.first = QdrantClient(":memory:")
        self.second = QdrantClient(":memory:")
        self.addCleanup(self.first.close)
        self.addCleanup(self.second.close)
        self.alice = Session({"https://shared.example": self.first,
                              "https://second.example": self.second}, self)

    def assert_disconnected(self):
        state = self.alice.state
        self.assertTrue(self.alice.stopped)
        self.assertEqual(state.databases, {})
        self.assertIsNone(state.qdrant_client)
        self.assertIsNone(state.llm)
        self.assertIsNone(state.embeddings)
        self.assertEqual(self.alice.uploader_keys, {})

    def test_clearing_any_credential_input_clears_the_stored_credential(self):
        for field in ("openai_api_key", "qdrant_url", "qdrant_api_key"):
            for blank in ("", "   "):
                with self.subTest(field=field, blank=blank):
                    self.alice.type(openai_api_key="openai", qdrant_url="https://shared.example",
                                    qdrant_api_key="qdrant")
                    self.alice.upload("products", "The widget weighs two kilograms")
                    self.assertFalse(self.alice.stopped)
                    self.assertIn("products", self.alice.state.databases)

                    self.alice.type(**{field: blank})

                    self.assertEqual(self.alice.state[field], "")
                    self.assert_disconnected()
                    self.alice.delete()

    def test_question_is_not_answered_after_a_credential_is_cleared(self):
        self.alice.upload("products", "The widget weighs two kilograms")
        self.alice.rerun()
        self.alice.questions[self.alice.question_key] = "The widget weighs two kilograms"
        self.alice.typed["qdrant_api_key"] = ""
        self.alice.submitting = True
        self.assertEqual(self.alice.rerun(), [])
        self.assertEqual((self.alice.routed, self.alice.web_questions), ([], []))
        self.assert_disconnected()

    def test_replaced_credentials_are_the_ones_used(self):
        opened = []
        connect = self.alice.connect
        self.alice.connect = lambda url, api_key: opened.append((url, api_key)) or connect(url, api_key)
        self.alice.type(qdrant_api_key="rotated-key")
        self.assertEqual(opened[-1], ("https://shared.example", "rotated-key"))
        self.assertEqual(self.alice.state.qdrant_api_key, "rotated-key")

    def test_unreachable_destination_leaves_no_connection_from_the_previous_one(self):
        self.alice.upload("products", "The widget weighs two kilograms")
        self.alice.type(qdrant_url="https://unknown.example")
        self.assert_disconnected()
        self.assertIn("Failed to connect to Qdrant: cannot reach https://unknown.example",
                      self.alice.errors())

    def test_switching_cluster_empties_the_question_box_and_asks_nothing(self):
        question = "What is the confidential acquisition price?"
        self.alice.upload("finance", "The confidential acquisition price is nine million")
        self.alice.llm_route = "finance"
        self.alice.ask(question)
        routed = list(self.alice.routed)
        for change in ({"qdrant_url": "https://second.example"}, {"qdrant_api_key": "rotated"},
                       {"qdrant_url": "https://shared.example", "qdrant_api_key": "qdrant"}):
            with self.subTest(change=change):
                self.alice.type(**change)
                self.assertFalse(self.alice.stopped)
                self.assertEqual(self.alice.question_box(), "")
                self.assertEqual(self.alice.web_questions, [])
                self.assertEqual(self.alice.routed, routed)

    def test_changing_only_the_openai_key_keeps_the_question_but_does_not_ask_it(self):
        question = "Revenue grew eleven percent"
        self.alice.upload("finance", question)
        self.alice.ask(question)
        written = self.alice.type(openai_api_key="rotated")
        self.assertEqual(self.alice.question_box(), question)
        self.assertFalse(any(str(line).startswith("### Answer") for line in written))

    def test_files_chosen_for_one_cluster_are_not_indexed_into_the_next(self):
        self.alice.upload("products", "Confidential price list")
        self.alice.upload("finance", "Confidential revenue")
        old_keys = set(self.alice.uploader_keys.values())

        for change in ({"qdrant_url": "https://second.example"},
                       {"qdrant_url": "https://second.example", "qdrant_api_key": "second-key"}):
            with self.subTest(change=change):
                self.alice.type(**change)
                self.alice.rerun()
                self.assertFalse(self.alice.stopped)
                self.assertFalse(set(self.alice.uploader_keys.values()) & old_keys)
                self.assertEqual(self.alice.all_collections(self.second), set())
                self.assertEqual(self.alice.state.databases, {})
                self.assertEqual(self.alice.ask("Confidential price list"), "WEB FALLBACK")
        self.assertEqual(self.alice.stored(self.first),
                         ["Confidential price list", "Confidential revenue"])

    def test_changing_only_the_key_also_resets_the_upload_widgets(self):
        self.alice.upload("products", "Confidential price list")
        old_keys = set(self.alice.uploader_keys.values())
        self.alice.type(qdrant_api_key="another-tenant-key")
        self.assertFalse(set(self.alice.uploader_keys.values()) & old_keys)
        self.alice.rerun()
        self.assertEqual(self.alice.stored(self.first), ["Confidential price list"])
        self.assertEqual(len(self.alice.all_collections(self.first)), 1)

    def test_changing_only_the_openai_key_keeps_documents_and_widgets(self):
        self.alice.upload("products", "Confidential price list")
        keys = dict(self.alice.uploader_keys)
        self.alice.type(openai_api_key="openai-2")
        self.assertEqual(self.alice.uploader_keys, keys)
        self.assertIn("products", self.alice.state.databases)
        self.assertEqual(self.alice.stored(self.first), ["Confidential price list"])

    def test_original_cluster_can_still_be_used_and_cleaned_up_after_switching_back(self):
        self.alice.upload("products", "Confidential price list")
        self.alice.type(qdrant_url="https://second.example")
        self.alice.upload("products", "Second cluster brochure")
        self.assertEqual(self.alice.stored(self.second), ["Second cluster brochure"])
        self.assertEqual(self.alice.stored(self.first), ["Confidential price list"])

        # Deleting on the second cluster leaves the first one's documents reachable.
        self.alice.delete()
        self.assertEqual(self.alice.all_collections(self.second), set())
        self.assertEqual(self.alice.stored(self.first), ["Confidential price list"])

        self.alice.type(qdrant_url="https://shared.example")
        self.assertIn("Confidential price list", self.alice.ask("Confidential price list"))
        self.alice.delete()
        self.assertEqual(self.alice.all_collections(self.first), set())

    def test_same_file_can_be_stored_on_both_clusters(self):
        self.alice.upload("products", "Shared brochure")
        self.alice.type(qdrant_url="https://second.example")
        self.alice.upload("products", "Shared brochure")
        self.assertEqual(self.alice.stored(self.second), ["Shared brochure"])


class FailedIngestionTests(unittest.TestCase):
    def setUp(self):
        self.cluster = QdrantClient(":memory:")
        self.addCleanup(self.cluster.close)
        self.alice = Session({"https://shared.example": self.cluster}, self)
        self.failure = patch.object(app.Qdrant, "add_documents",
                                    side_effect=RuntimeError("embedding quota exhausted"))

    def test_failed_first_upload_leaves_no_collection_to_route_to(self):
        self.alice.choose_files("products", ["The widget weighs two kilograms"])
        with self.failure:
            self.alice.rerun()
        self.assertEqual(self.alice.errors(), [
            "Could not store the documents: embedding quota exhausted. Upload them again to retry."])
        self.assertEqual(self.alice.all_collections(), set())
        self.assertEqual(self.alice.state.databases, {})
        self.alice.llm_route = "products"
        with self.failure:   # the widget still holds the file, so the upload is retried
            assert_asks_for_upload(self, self.alice, "The widget weighs two kilograms", "products")
        self.assertEqual(self.alice.all_collections(), set())

    def test_retry_after_a_failed_upload_stores_the_file_once(self):
        self.alice.choose_files("products", ["The widget weighs two kilograms"])
        with self.failure:
            self.alice.rerun()
        self.alice.rerun()   # the widget still holds the file
        self.alice.rerun()
        self.assertEqual(self.alice.stored(), ["The widget weighs two kilograms"])
        self.assertIn("two kilograms", self.alice.ask("The widget weighs two kilograms"))

    def test_empty_collection_that_could_not_be_removed_is_not_routed_to(self):
        self.alice.choose_files("products", ["The widget weighs two kilograms"])
        with self.failure, patch.object(self.cluster, "delete_collection",
                                        side_effect=ConnectionError("cluster unreachable")):
            self.alice.rerun()
        warning, = [call.args[0] for call in self.alice.ui.warning.call_args_list]
        self.assertRegex(warning, "^Could not remove the empty collection products_collection_"
                                  "[0-9a-f]{32}: cluster unreachable$")
        self.assertEqual(len(self.alice.all_collections()), 1)
        self.assertEqual(self.alice.state.databases, {})

        self.alice.llm_route = "products"
        with self.failure:
            self.alice.rerun()   # reconnects and finds the empty collection
            self.assertEqual(self.alice.state.databases, {})
            assert_asks_for_upload(self, self.alice, "The widget weighs two kilograms", "products")
        self.alice.rerun()
        self.assertEqual(self.alice.stored(), ["The widget weighs two kilograms"])
        self.assertIn("products", self.alice.state.databases)

    def test_failed_upload_to_a_filled_database_keeps_its_documents(self):
        self.alice.upload("products", "The widget weighs two kilograms")
        self.alice.choose_files("products", ["The gadget weighs five kilograms"])
        with self.failure:
            self.alice.rerun()
        self.assertEqual(len(self.alice.errors()), 1)
        self.assertEqual(self.alice.stored(), ["The widget weighs two kilograms"])
        self.assertIn("products", self.alice.state.databases)
        self.assertIn("two kilograms", self.alice.ask("The widget weighs two kilograms"))

    def test_retry_after_a_partly_stored_file_adds_no_duplicate_chunks(self):
        self.alice.upload("products", "The widget weighs two kilograms")
        lines = [f"Catalogue entry {number}" for number in range(100)]   # stored in two batches
        self.alice.choose_files("products", lines)
        upsert, calls = self.cluster.upsert, []

        def fail_second_batch(*args, **kwargs):
            calls.append(1)
            if len(calls) == 2:
                raise ConnectionError("cluster unreachable")
            return upsert(*args, **kwargs)

        with patch.object(self.cluster, "upsert", side_effect=fail_second_batch):
            self.alice.rerun()
        self.assertEqual(len(self.alice.errors()), 1)
        # The first batch reached the existing collection before the failure.
        self.assertEqual(len(self.alice.stored()), 65)

        self.alice.rerun()
        self.assertEqual(self.alice.stored(), sorted(lines + ["The widget weighs two kilograms"]))

    def test_partly_stored_first_upload_is_removed_with_its_new_collection(self):
        lines = [f"Catalogue entry {number}" for number in range(100)]
        self.alice.choose_files("products", lines)
        upsert, calls = self.cluster.upsert, []

        def fail_second_batch(*args, **kwargs):
            calls.append(1)
            if len(calls) == 2:
                raise ConnectionError("cluster unreachable")
            return upsert(*args, **kwargs)

        with patch.object(self.cluster, "upsert", side_effect=fail_second_batch):
            self.alice.rerun()
        self.assertEqual(self.alice.all_collections(), set())
        self.assertEqual(self.alice.state.databases, {})
        self.alice.rerun()
        self.assertEqual(self.alice.stored(), sorted(lines))

    def test_collection_is_removed_when_it_cannot_be_opened(self):
        self.alice.choose_files("products", ["The widget weighs two kilograms"])
        with patch.object(app, "_open_database", side_effect=RuntimeError("vector store rejected")):
            self.alice.rerun()
        self.assertEqual(self.alice.errors(), [
            "Could not store the documents: vector store rejected. Upload them again to retry."])
        self.assertEqual(self.alice.all_collections(), set())
        self.assertEqual(self.alice.state.databases, {})
        self.alice.rerun()   # the widget still holds the file
        self.assertEqual(self.alice.stored(), ["The widget weighs two kilograms"])

    def test_filled_collection_is_kept_when_it_cannot_be_opened(self):
        self.alice.upload("products", "The widget weighs two kilograms")
        self.alice.choose_files("products", ["The gadget weighs five kilograms"])
        opened = app._open_database
        calls = []

        def fail_for_upload(client, db_type):
            calls.append(db_type)
            if len(calls) > 1:   # the first call reopens the collection on connect
                raise RuntimeError("vector store rejected")
            return opened(client, db_type)

        with patch.object(app, "_open_database", fail_for_upload):
            self.alice.rerun()
        self.assertEqual(len(self.alice.errors()), 1)
        self.assertEqual(self.alice.stored(), ["The widget weighs two kilograms"])

    def test_failure_in_one_database_does_not_block_the_others(self):
        self.alice.choose_files("products", ["The widget weighs two kilograms"])
        self.alice.choose_files("finance", ["Revenue grew eleven percent"])
        add = app.Qdrant.add_documents

        def fail_products(store, documents, **kwargs):
            if store.collection_name.startswith("products"):
                raise RuntimeError("embedding quota exhausted")
            return add(store, documents, **kwargs)

        with patch.object(app.Qdrant, "add_documents", fail_products):
            self.alice.rerun()
        self.assertEqual(self.alice.stored(), ["Revenue grew eleven percent"])
        self.assertEqual(list(self.alice.state.databases), ["finance"])


if __name__ == "__main__":
    unittest.main()
