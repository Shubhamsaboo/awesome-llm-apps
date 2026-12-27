"""Sidebar credentials: cleared inputs are honoured and stale connections dropped.

Offline. main() runs for real on each simulated Streamlit rerun; the Streamlit
UI, the Qdrant and embedder constructors and document indexing are stand-ins.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import legal_agent_team as app


class State(dict):
    """st.session_state: kept across reruns, readable as items or attributes."""
    __setattr__ = dict.__setitem__

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name) from None


class Stopped(Exception):
    """st.stop(): Streamlit ends the script run here."""


class Browser:
    """One browser session of the app."""

    LABELS = {"OpenAI API Key": "openai", "Qdrant API Key": "qdrant_key", "Qdrant URL": "qdrant_url"}

    def __init__(self, monkeypatch):
        self.state = State()
        self.typed = {"openai": "openai-1", "qdrant_key": "qdrant-key-1",
                      "qdrant_url": "https://cluster-1.example"}
        self.files = {}          # upload widget key -> file it holds
        self.uploader_key = None
        self.databases = []      # every vector database the app opened
        self.indexed = []        # (database, file) for every contract indexed
        self.index_error = None
        self.stopped = False
        monkeypatch.setattr(app, "Qdrant", self.open_database)
        monkeypatch.setattr(app, "OpenAIEmbedder", lambda **kwargs: SimpleNamespace(**kwargs))
        monkeypatch.setattr(app, "process_document", self.index)
        monkeypatch.setattr(app, "build_legal_team", lambda knowledge: SimpleNamespace(knowledge=knowledge))
        self.monkeypatch = monkeypatch

    def open_database(self, **kwargs):
        database = SimpleNamespace(**kwargs)
        self.databases.append(database)
        return database

    def index(self, uploaded_file, database):
        if self.index_error:
            raise self.index_error
        self.indexed.append((database, uploaded_file))
        return SimpleNamespace(database=database, contract=uploaded_file)

    def rerun(self, **typed):
        """One Streamlit script run; the inputs show what the user last typed."""
        self.typed.update(typed)
        st = MagicMock()
        st.session_state = self.state
        st.sidebar.__enter__.return_value = st.sidebar
        st.text_input.side_effect = lambda label, **kwargs: self.typed[self.LABELS[label]]

        def file_uploader(label, *, key, **kwargs):
            # An upload widget keeps its file for as long as its key stays the same.
            self.uploader_key = key
            return self.files.get(key)

        def stop():
            raise Stopped()

        st.file_uploader.side_effect = file_uploader
        st.selectbox.return_value = "Contract Review"
        st.button.return_value = False
        st.stop.side_effect = stop
        self.ui, self.uploader_key, self.stopped = st, None, False
        self.monkeypatch.setattr(app, "st", st)
        try:
            app.main()
        except Stopped:
            self.stopped = True
        return self.state

    def choose_contract(self, content=b"%PDF contract"):
        self.rerun()
        contract = SimpleNamespace(name="contract.pdf", getvalue=lambda: content)
        self.files[self.uploader_key] = contract
        self.rerun()
        return contract


@pytest.fixture
def browser(monkeypatch):
    return Browser(monkeypatch)


def assert_nothing_from_old_credentials(state):
    assert state.legal_team is None
    assert state.knowledge_base is None
    assert state.active_contract is None


def test_contract_is_indexed_once_with_the_typed_credentials(browser):
    contract = browser.choose_contract()
    state = browser.rerun()
    state = browser.rerun()
    assert [(db.url, db.api_key, db.embedder.api_key) for db, _ in browser.indexed] == [
        ("https://cluster-1.example", "qdrant-key-1", "openai-1")]
    assert browser.indexed[0][1] is contract
    assert state.legal_team.knowledge.database is state.vector_db


@pytest.mark.parametrize("field,stored", [("openai", "openai_api_key"),
                                           ("qdrant_key", "qdrant_api_key"),
                                           ("qdrant_url", "qdrant_url")])
@pytest.mark.parametrize("blank", ["", "   "])
def test_clearing_an_input_clears_the_credential_and_what_was_built_with_it(browser, field, stored, blank):
    browser.choose_contract()
    assert browser.state.legal_team is not None

    state = browser.rerun(**{field: blank})

    assert state[stored] == ""
    assert state.vector_db is None
    assert_nothing_from_old_credentials(state)
    assert browser.uploader_key is None            # the upload section is not shown
    browser.ui.warning.assert_called_once_with("Please configure all API credentials to proceed")
    assert len(browser.indexed) == 1


def test_cleared_credential_stays_cleared_on_later_reruns(browser):
    browser.choose_contract()
    browser.rerun(qdrant_key="")
    state = browser.rerun()
    assert state.qdrant_api_key == ""
    assert state.vector_db is None
    assert len(browser.databases) == 2     # connect, index; nothing after the key was cleared


@pytest.mark.parametrize("change,expected", [
    ({"qdrant_key": "qdrant-key-2"}, ("https://cluster-1.example", "qdrant-key-2")),
    ({"qdrant_url": "https://cluster-2.example"}, ("https://cluster-2.example", "qdrant-key-1")),
])
def test_new_qdrant_destination_reconnects_and_does_not_receive_the_old_contract(browser, change, expected):
    browser.choose_contract()
    old_widget, old_database = browser.uploader_key, browser.state.vector_db

    state = browser.rerun(**change)
    state = browser.rerun()

    assert browser.uploader_key != old_widget
    assert len(browser.indexed) == 1               # nothing was sent to the new destination
    assert state.vector_db is not old_database
    assert (state.vector_db.url, state.vector_db.api_key) == expected
    assert_nothing_from_old_credentials(state)
    browser.ui.info.assert_any_call("👈 Please upload a legal document to begin analysis")

    contract = browser.choose_contract(b"%PDF second contract")
    database, indexed = browser.indexed[-1]
    assert indexed is contract
    assert (database.url, database.api_key) == expected
    assert browser.state.legal_team is not None


def test_restoring_the_previous_destination_does_not_revive_its_team(browser):
    browser.choose_contract()
    browser.rerun(qdrant_key="qdrant-key-2")
    state = browser.rerun(qdrant_key="qdrant-key-1")
    assert_nothing_from_old_credentials(state)
    assert len(browser.indexed) == 1
    assert state.vector_db.api_key == "qdrant-key-1"


def test_new_openai_key_reindexes_the_same_contract_with_the_new_embedder(browser):
    contract = browser.choose_contract()
    widget = browser.uploader_key

    state = browser.rerun(openai="openai-2")

    assert browser.uploader_key == widget          # same Qdrant destination, same widget
    assert [(db.embedder.api_key, file) for db, file in browser.indexed] == [
        ("openai-1", contract), ("openai-2", contract)]
    assert state.vector_db.embedder.api_key == "openai-2"
    assert state.legal_team.knowledge.database.embedder.api_key == "openai-2"


def test_moving_text_between_two_inputs_counts_as_a_change(browser):
    browser.rerun(qdrant_key="ab", qdrant_url="c")
    browser.choose_contract()
    widget = browser.uploader_key
    state = browser.rerun(qdrant_key="a", qdrant_url="bc")
    assert browser.uploader_key != widget
    assert_nothing_from_old_credentials(state)


def test_failed_indexing_after_a_key_change_leaves_no_team_from_the_old_key(browser):
    browser.choose_contract()
    browser.index_error = PermissionError("invalid api key")

    state = browser.rerun(openai="rejected-key")

    assert browser.stopped
    assert_nothing_from_old_credentials(state)
    browser.ui.error.assert_called_with("Indexing failed. Check your keys and retry.")

    browser.index_error = None
    state = browser.rerun(openai="openai-2")
    assert state.legal_team.knowledge.database.embedder.api_key == "openai-2"


def test_session_state_holds_no_second_copy_of_the_keys(browser):
    browser.choose_contract()
    state = browser.state
    for value, home in (("openai-1", "openai_api_key"), ("qdrant-key-1", "qdrant_api_key")):
        assert [key for key, stored in state.items()
                if isinstance(stored, str) and value in stored] == [home]
    assert len(state.connection_identity) == 64
