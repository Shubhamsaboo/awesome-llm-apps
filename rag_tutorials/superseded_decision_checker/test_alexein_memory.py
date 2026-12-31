"""Offline tests for the optional Alexein log: the real client with its HTTP transport replaced."""

import json
import unittest

try:
    import httpx
    from alexein import Memory
except ImportError as error:
    raise unittest.SkipTest("needs: uv sync --frozen --extra alexein") from error

import app
from alexein_memory import AlexeinMemory
from checker import Draft, check
from memory import load_decisions

DECISIONS = load_decisions(app.LOG)


def excerpt(ref: str, topic: str, date: str, text: str) -> dict:
    return {
        "type": "excerpt", "ref": ref, "session": f"{topic}:{date}", "date": f"{date}T00:00:00Z",
        "text": text, "roles": [],
    }  # fmt: skip


APRIL = excerpt("mem_2", "launch-date", "2026-10-20", "Priya: The app launch moves to April 7.")
MAY = excerpt("mem_3", "launch-date", "2026-11-30", "Sam: We are going with May 12 instead.")


class FakeAlexein:
    """Answers each route with a fixed body and records what was sent."""

    def __init__(self, **answers: dict) -> None:
        self.answers, self.sent = answers, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        route = request.url.path.rsplit("/", 1)[-1]
        self.sent.append((route, request.headers["X-Alexein-User"], json.loads(request.content)))
        return httpx.Response(200, json=self.answers[route])

    def memory(self) -> AlexeinMemory:
        http = httpx.Client(transport=httpx.MockTransport(self))
        return AlexeinMemory(Memory("test-key", http_client=http).user("decision-log-demo"))


class AlexeinTest(unittest.TestCase):
    def test_save_sends_every_decision_with_its_date_topic_and_id(self) -> None:
        fake = FakeAlexein(add={"items": []})
        fake.memory().save(DECISIONS)
        route, user, body = fake.sent[0]
        self.assertEqual((route, user, len(body["items"])), ("add", "decision-log-demo", len(DECISIONS)))
        self.assertTrue(body["wait"])
        self.assertEqual(
            body["items"][0],
            {
                "id": "launch-date:2026-09-14",
                "session": "launch-date:2026-09-14",
                "about": ["topic:launch-date"],
                "at": "2026-09-14",
                "author": "Priya",
                "text": "We launch the mobile app on March 3.",
            },
        )

    def test_an_old_source_is_caught_by_the_second_read(self) -> None:
        fake = FakeAlexein(
            search={"answerable": True, "memories": [{"type": "fact", "ref": "f", "text": "x"}, APRIL]},
            latest={"memories": [{**MAY, "text": "message · We are going with"}]},
            open={"memory": MAY},
        )
        memory = fake.memory()
        retrieved = memory.search(app.SAMPLE_QUESTION)
        verdict = check(Draft("April 7.", "mem_2", "moves to April 7"), retrieved, memory)
        self.assertEqual(verdict.code, "SUPERSEDED")
        self.assertEqual(verdict.newer.text, MAY["text"])
        self.assertEqual(fake.sent[1][2], {"k": 1, "filters": {"mentions": "topic:launch-date"}})

    def test_a_question_memory_cannot_answer_returns_no_notes(self) -> None:
        fake = FakeAlexein(search={"answerable": False, "memories": [APRIL]})
        self.assertEqual(fake.memory().search("Who won the chess match?"), [])

    def test_forget_names_only_the_sample_decisions(self) -> None:
        fake = FakeAlexein(forget={"erased": {"items": 7}, "complete": True})
        self.assertEqual(fake.memory().forget(DECISIONS), 7)
        self.assertEqual(fake.sent[0][2]["items"][0], "launch-date:2026-09-14")


if __name__ == "__main__":
    unittest.main()
