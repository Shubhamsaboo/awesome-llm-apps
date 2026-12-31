"""The decision log: a JSON file and a keyword search over it."""

import json
import re
from pathlib import Path

from checker import Note

STOP_WORDS = set("a an and are at do for how in is it of on our the to was we what when which who".split())


def load_decisions(path: Path) -> list[dict[str, str]]:
    return json.loads(path.read_text(encoding="utf-8"))


class LocalMemory:
    """Keyword search over the file. It runs offline and misses notes that use other words."""

    def __init__(self, decisions: list[dict[str, str]]) -> None:
        self.notes = [
            Note(f"n{number}", d["topic"], d["date"], f"{d['by']}: {d['text']}")
            for number, d in enumerate(decisions, start=1)
        ]

    def search(self, question: str) -> list[Note]:
        wanted = _words(question)
        scored = [(len(wanted & _words(note.text)), note) for note in self.notes]
        hits = [pair for pair in scored if pair[0]]
        return [note for _, note in sorted(hits, key=lambda pair: -pair[0])[:3]]

    def newest(self, topic: str) -> Note | None:
        return max((n for n in self.notes if n.topic == topic), key=lambda n: n.date, default=None)


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower())) - STOP_WORDS
