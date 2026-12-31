"""Offline tests. The model is mocked."""

import contextlib
import io
import os
import unittest
from unittest import mock

import app
from checker import Draft, Note, check
from memory import LocalMemory, load_decisions

DECISIONS = load_decisions(app.LOG)
QUESTION = app.SAMPLE_QUESTION


class CheckerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.memory = LocalMemory(DECISIONS)

    def code(self, question: str, draft: Draft) -> str:
        return check(draft, self.memory.search(question), self.memory).code

    def test_fixed_drafts(self) -> None:
        codes = [self.code(question, draft) for question, draft in app.examples()]
        self.assertEqual(
            codes,
            ["SUPERSEDED", "SUPERSEDED", "QUOTE_NOT_FOUND", "CURRENT", "UNKNOWN_SOURCE"],
        )

    def test_search_misses_the_newest_note_and_the_check_still_finds_it(self) -> None:
        retrieved = self.memory.search(QUESTION)
        self.assertNotIn("n3", [note.ref for note in retrieved])
        verdict = check(Draft("April 7.", "n2", "moves to April 7"), retrieved, self.memory)
        self.assertEqual((verdict.code, verdict.newer.ref), ("SUPERSEDED", "n3"))

    def test_a_note_that_was_not_retrieved_cannot_be_cited(self) -> None:
        self.assertEqual(self.code(QUESTION, Draft("May 12.", "n3", "May 12")), "UNKNOWN_SOURCE")

    def test_an_empty_quote_is_rejected(self) -> None:
        self.assertEqual(self.code(QUESTION, Draft("April 7.", "n2", "  ")), "QUOTE_NOT_FOUND")

    def test_two_notes_with_one_timestamp_are_not_called_current(self) -> None:
        old, new = Note("a", "t", "2026-10-01", "Blue."), Note("b", "t", "2026-10-01", "Green.")
        memory = mock.Mock(newest=lambda topic: new)
        self.assertEqual(check(Draft("Blue.", "a", "Blue."), [old], memory).code, "SUPERSEDED")


class AnswerTest(unittest.TestCase):
    def run_answer(self, question: str, *drafts: Draft):
        model = mock.Mock(side_effect=drafts)
        with contextlib.redirect_stdout(io.StringIO()):
            return app.answer(question, LocalMemory(DECISIONS), model), model

    def test_the_newer_note_is_offered_once(self) -> None:
        old = Draft("April 7.", "n2", "moves to April 7")
        verdict, model = self.run_answer(QUESTION, old, Draft("May 12.", "n3", "May 12"))
        self.assertTrue(verdict.ok)
        self.assertEqual(model.call_args_list[1].args[1][0].ref, "n3")

    def test_a_stubborn_model_stops_after_two_drafts(self) -> None:
        old = Draft("April 7.", "n2", "moves to April 7")
        verdict, model = self.run_answer(QUESTION, old, old, old)
        self.assertEqual((verdict.code, model.call_count), ("SUPERSEDED", 2))

    def test_no_notes_means_no_model_call(self) -> None:
        verdict, model = self.run_answer("Who won the chess match?")
        self.assertIsNone(verdict)
        model.assert_not_called()

    def test_the_model_id_comes_from_the_environment(self) -> None:
        with mock.patch.dict(os.environ, {"OPENAI_MODEL": "my-model"}), mock.patch("openai.OpenAI") as client:
            parse = client.return_value.responses.parse
            parse.return_value.output_parsed = Draft("May 12.", "n3", "May 12")
            app.ask_model(QUESTION, [Note("n3", "launch-date", "2026-11-30", "Sam: May 12.")])
        self.assertEqual(parse.call_args.kwargs["model"], "my-model")


if __name__ == "__main__":
    unittest.main()
