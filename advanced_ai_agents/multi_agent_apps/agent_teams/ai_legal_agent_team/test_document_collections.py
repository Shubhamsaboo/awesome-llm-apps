"""Offline checks that each contract gets its own Qdrant collection.

The app used one collection, legal_documents, for every upload, so the analysis
of one contract could retrieve text of another one, also across sessions.
No network access and no API key are needed: Qdrant, the knowledge base and the
team are fakes.
"""

from unittest.mock import MagicMock

import pytest

import legal_agent_team as app


class SessionState(dict):
    """Stands in for st.session_state, which also allows attribute access."""

    __getattr__ = dict.__getitem__
    __setattr__ = dict.__setitem__


class FakeUpload:
    def __init__(self, name, content):
        self.name = name
        self.content = content

    def getvalue(self):
        return self.content


class FakeQdrant:
    lag = 0  # how many counts still miss points that were already sent

    def __init__(self, collection, **kwargs):
        self.collection = collection
        self.points = 0
        self.counts_before_visible = FakeQdrant.lag

    def exists(self):
        return self.points > 0  # Qdrant creates the collection with the first points

    def get_count(self):
        if self.counts_before_visible:
            self.counts_before_visible -= 1
            return 0
        return self.points


class FakeKnowledge:
    inserted = []
    embedding_fails = False
    error = None

    def __init__(self, vector_db=None):
        self.vector_db = vector_db

    def insert(self, path):
        if FakeKnowledge.error:
            raise FakeKnowledge.error
        if FakeKnowledge.embedding_fails:
            return  # agno logs the embedding error, for example of a wrong OpenAI key
        with open(path, "rb") as handle:
            FakeKnowledge.inserted.append((self.vector_db.collection, handle.read()))
        self.vector_db.points += 1


class Session:
    """One browser session: its own state, rerun once per upload or click."""

    def __init__(self, monkeypatch):
        self.state = SessionState()
        self.monkeypatch = monkeypatch

    def rerun(self, upload):
        st = MagicMock()
        st.session_state = self.state
        st.text_input.return_value = "offline"
        st.file_uploader.return_value = upload
        st.selectbox.return_value = "Contract Review"
        st.button.return_value = False
        self.monkeypatch.setattr(app, "st", st)
        self.st = st
        app.main()
        # The collection the team of this session searches now.
        team = self.state.legal_team
        return team.vector_db.collection if team else None


@pytest.fixture(autouse=True)
def fakes(monkeypatch):
    FakeKnowledge.inserted = []
    FakeKnowledge.embedding_fails = False
    FakeKnowledge.error = None
    FakeQdrant.lag = 0
    monkeypatch.setattr(app.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(app, "Qdrant", FakeQdrant)
    monkeypatch.setattr(app, "Knowledge", FakeKnowledge)
    monkeypatch.setattr(app, "OpenAIEmbedder", MagicMock())
    monkeypatch.setattr(app, "build_legal_team", lambda knowledge_base: knowledge_base)


def test_a_second_contract_is_not_stored_with_the_first(monkeypatch):
    session = Session(monkeypatch)
    first = session.rerun(FakeUpload("contract.pdf", b"%PDF lease"))
    second = session.rerun(FakeUpload("contract.pdf", b"%PDF employment"))

    assert first != second
    assert FakeKnowledge.inserted == [(first, b"%PDF lease"), (second, b"%PDF employment")]


def test_rerun_or_same_content_under_another_name_is_not_stored_again(monkeypatch):
    session = Session(monkeypatch)
    first = session.rerun(FakeUpload("contract.pdf", b"%PDF lease"))
    assert session.rerun(FakeUpload("contract.pdf", b"%PDF lease")) == first
    assert session.rerun(FakeUpload("copy.pdf", b"%PDF lease")) == first
    assert len(FakeKnowledge.inserted) == 1


def test_going_back_to_an_earlier_contract_searches_its_own_collection(monkeypatch):
    session = Session(monkeypatch)
    first = session.rerun(FakeUpload("lease.pdf", b"%PDF lease"))
    session.rerun(FakeUpload("employment.pdf", b"%PDF employment"))
    assert session.rerun(FakeUpload("lease.pdf", b"%PDF lease")) == first
    assert len(FakeKnowledge.inserted) == 2


def test_two_sessions_never_share_a_collection(monkeypatch):
    upload = FakeUpload("contract.pdf", b"%PDF lease")
    first = Session(monkeypatch).rerun(upload)
    second = Session(monkeypatch).rerun(upload)

    assert first != second
    assert "legal_documents" not in (first, second)


def test_document_without_stored_points_is_an_error_and_can_be_retried(monkeypatch):
    session = Session(monkeypatch)
    upload = FakeUpload("lease.pdf", b"%PDF lease")
    FakeKnowledge.embedding_fails = True
    assert session.rerun(upload) is None
    assert session.st.error.called
    assert session.state.processed_files == {}

    FakeKnowledge.embedding_fails = False
    assert session.rerun(upload) is not None
    assert len(FakeKnowledge.inserted) == 1


def test_points_that_become_visible_after_the_insert_count_as_stored(monkeypatch):
    FakeQdrant.lag = 3  # agno sends the points without waiting until Qdrant applied them
    session = Session(monkeypatch)
    assert session.rerun(FakeUpload("lease.pdf", b"%PDF lease")) is not None
    assert not session.st.error.called
    assert len(FakeKnowledge.inserted) == 1


def test_contract_that_failed_is_not_answered_by_the_team_of_the_earlier_one(monkeypatch):
    session = Session(monkeypatch)
    session.rerun(FakeUpload("lease.pdf", b"%PDF lease"))
    FakeKnowledge.error = RuntimeError("Qdrant is unavailable")
    assert session.rerun(FakeUpload("employment.pdf", b"%PDF employment")) is None
    assert session.state.knowledge_base is None
