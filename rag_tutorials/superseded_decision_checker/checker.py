"""Decide whether a drafted answer may be shown. No model is involved."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Note:
    """One decision as somebody stated it, on the day they stated it."""

    ref: str
    topic: str
    date: str  # ISO 8601, so string order is time order
    text: str


@dataclass(frozen=True)
class Draft:
    """What the model must return: an answer, the note it used, and the words it relied on."""

    answer: str
    ref: str
    quote: str


@dataclass(frozen=True)
class Verdict:
    code: str
    source: Note | None = None
    newer: Note | None = None

    @property
    def ok(self) -> bool:
        return self.code == "CURRENT"


class DecisionMemory(Protocol):
    def search(self, question: str) -> list[Note]:
        """The notes most relevant to a question. May miss some."""
        ...

    def newest(self, topic: str) -> Note | None:
        """The last note on a topic, by date. Must not depend on relevance."""
        ...


def check(draft: Draft, retrieved: list[Note], memory: DecisionMemory) -> Verdict:
    source = next((note for note in retrieved if note.ref == draft.ref), None)
    if source is None:
        return Verdict("UNKNOWN_SOURCE")
    if not _squash(draft.quote) or _squash(draft.quote) not in _squash(source.text):
        return Verdict("QUOTE_NOT_FOUND", source)
    # The search result cannot prove that nothing newer exists, so ask by topic and time.
    newest = memory.newest(source.topic)
    if newest is None:
        return Verdict("TOPIC_NOT_FOUND", source)
    if newest.ref != source.ref and newest.date >= source.date:
        return Verdict("SUPERSEDED", source, newest)
    return Verdict("CURRENT", source)


def _squash(text: str) -> str:
    return " ".join(text.split())
