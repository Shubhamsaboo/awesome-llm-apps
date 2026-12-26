"""Offline checks that each contract gets its own Qdrant collection, stored once.

The app stored every upload in one collection, legal_knowledge, again on every
Streamlit rerun. Qdrant, Ollama, the knowledge base and the team are fakes.
"""

import sys
from unittest.mock import MagicMock

import pytest

# The Ollama client is not needed offline.
sys.modules.setdefault("agno.models.ollama", MagicMock())
sys.modules.setdefault("agno.knowledge.embedder.ollama", MagicMock())

import local_legal_agent as app  # noqa: E402


class SessionState(dict):
    __getattr__ = dict.__getitem__
    __setattr__ = dict.__setitem__


class FakeUpload:
    def __init__(self, name, content):
        self.name = name
        self.content = content

    def getvalue(self):
        return self.content

    getbuffer = getvalue


class FakeQdrant:
    def __init__(self, collection, **kwargs):
        self.collection = collection


class FakeKnowledge:
    stored = []
    error = None

    def __init__(self, vector_db=None):
        self.vector_db = vector_db

    def add_content(self, path):
        if FakeKnowledge.error:
            raise FakeKnowledge.error
        with open(path, "rb") as handle:
            FakeKnowledge.stored.append((self.vector_db.collection, handle.read()))


class Session:
    def __init__(self, monkeypatch):
        self.state = SessionState()
        self.monkeypatch = monkeypatch

    def rerun(self, upload):
        st = MagicMock()
        st.session_state = self.state
        st.file_uploader.return_value = upload
        st.selectbox.return_value = "Contract Review"
        st.button.return_value = False
        self.monkeypatch.setattr(app, "st", st)
        app.main()
        # The collection the team of this session searches now.
        team = self.state.legal_team
        return team.vector_db.collection if team else None


@pytest.fixture(autouse=True)
def fakes(monkeypatch):
    FakeKnowledge.stored = []
    FakeKnowledge.error = None
    monkeypatch.setattr(app, "Qdrant", FakeQdrant)
    monkeypatch.setattr(app, "Knowledge", FakeKnowledge)
    monkeypatch.setattr(app, "Agent", MagicMock())
    monkeypatch.setattr(app, "Team", lambda **kwargs: kwargs["knowledge"])


def test_a_second_contract_is_not_stored_with_the_first(monkeypatch):
    session = Session(monkeypatch)
    first = session.rerun(FakeUpload("contract.pdf", b"%PDF lease"))
    second = session.rerun(FakeUpload("contract.pdf", b"%PDF employment"))

    assert first != second
    assert FakeKnowledge.stored == [(first, b"%PDF lease"), (second, b"%PDF employment")]


def test_rerun_does_not_store_the_contract_again(monkeypatch):
    session = Session(monkeypatch)
    first = session.rerun(FakeUpload("contract.pdf", b"%PDF lease"))
    assert session.rerun(FakeUpload("contract.pdf", b"%PDF lease")) == first
    assert len(FakeKnowledge.stored) == 1


def test_two_sessions_never_share_a_collection(monkeypatch):
    upload = FakeUpload("contract.pdf", b"%PDF lease")
    first = Session(monkeypatch).rerun(upload)
    second = Session(monkeypatch).rerun(upload)

    assert first != second
    assert "legal_knowledge" not in (first, second)


def test_contract_that_failed_is_not_answered_by_the_team_of_the_earlier_one(monkeypatch):
    session = Session(monkeypatch)
    session.rerun(FakeUpload("lease.pdf", b"%PDF lease"))
    FakeKnowledge.error = RuntimeError("Qdrant is unavailable")
    assert session.rerun(FakeUpload("employment.pdf", b"%PDF employment")) is None
    assert session.state.knowledge_base is None
