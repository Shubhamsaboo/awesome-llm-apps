"""Optional: keep the log in Alexein, a hosted memory API, instead of the JSON file."""

from typing import Any

from checker import Note


class AlexeinMemory:
    """`search` and `newest` from Alexein, which searches by meaning.

    `user` is `alexein.Memory().user("some-id")`: one separate memory inside your project.
    """

    def __init__(self, user: Any) -> None:
        self.user = user

    def save(self, decisions: list[dict[str, str]]) -> None:
        # The id makes a second run an edit, not a duplicate. Each decision gets a session of its
        # own, which carries the topic back on every read.
        self.user.add(
            [
                {
                    "id": _session(d),
                    "session": _session(d),
                    "about": [f"topic:{d['topic']}"],
                    "at": d["date"],
                    "author": d["by"],
                    "text": d["text"],
                }
                for d in decisions
            ],
            wait=True,
        )

    def search(self, question: str) -> list[Note]:
        found = self.user.search(question)
        if found.answerable is False:
            return []
        return [_note(excerpt) for excerpt in found.excerpts if excerpt.session]

    def newest(self, topic: str) -> Note | None:
        # Ordered by when it was said, never ranked, and only this topic.
        latest = self.user.latest(k=1, filters={"mentions": f"topic:{topic}"})
        for excerpt in latest:
            # `latest` returns the opening words. `open` returns the note whole.
            return _note(excerpt, self.user.open(excerpt.ref).memory.text)
        return None

    def forget(self, decisions: list[dict[str, str]]) -> int:
        return self.user.forget(items=[_session(d) for d in decisions]).erased.items


def _session(decision: dict[str, str]) -> str:
    return f"{decision['topic']}:{decision['date']}"


def _note(excerpt: Any, text: str | None = None) -> Note:
    topic = (excerpt.session or "").rpartition(":")[0]
    return Note(excerpt.ref, topic, excerpt.date or "", text or excerpt.text)
