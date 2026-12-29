import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

import httpx

from app import main, suggest
from captions import parse_srt, render, shorten

SAMPLE = Path(__file__).with_name("sample.srt")
TIMING = "00:00:00,500 --> 00:00:02,000"


class CaptionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cues = parse_srt(SAMPLE.read_text(encoding="utf-8"), 17)

    def test_budget_rounds_down_and_counts_break_as_space(self) -> None:
        cue = parse_srt(f"\ufeff7\r\n{TIMING}\r\n123\r\n567\r\n", 5)[0]
        self.assertEqual(cue.limit, 7)
        self.assertFalse(cue.too_fast)
        self.assertEqual(cue.line, "123 567")
        self.assertEqual(render([cue]), f"7\n{TIMING}\n123\n567\n")

    def test_rejects_ambiguous_input(self) -> None:
        block = f"1\n{TIMING}\nHello"
        for malformed in (
            "",
            block + "\n\n" + block,
            block + "\n2\n" + TIMING + "\nMore",
            block + "\n\n01\n" + TIMING + "\nAgain",
            block.replace("02,000", "00,500"),
            block.replace("00,500", "61,000"),
            block.replace("Hello", "<i>Hello</i>"),
            block.replace("Hello", ""),
        ):
            with self.subTest(malformed=malformed), self.assertRaises(ValueError):
                parse_srt(malformed, 17)
        with self.assertRaises(ValueError):
            parse_srt(block, 0)

    def test_retry_only_rejected_cues_and_keep_timing(self) -> None:
        ask = Mock(
            side_effect=[
                {"1": "unrequested", "2": "Go to platform 12!", "3": "Only 6 minutes!"},
                {"2": "ignored", "3": "Only 5 minutes!"},
            ]
        )
        draft = shorten(self.cues, ask)
        first, second = [call.args[0] for call in ask.call_args_list]
        self.assertEqual(set(first), {"2", "3"})
        self.assertEqual(first["2"]["max_chars"], 34)
        self.assertEqual(list(second), ["3"])
        self.assertIn("numbers", second["3"]["feedback"])
        self.assertEqual(draft[0], self.cues[0])
        self.assertEqual(draft[1].text, "Go to platform 12!")
        self.assertEqual(draft[2].text, "Only 5 minutes!")
        self.assertEqual([c.timing for c in draft], [c.timing for c in self.cues])
        self.assertEqual(parse_srt(render(draft), 17), draft)

    def test_bad_edits_fall_back_to_source_after_two_calls(self) -> None:
        for proposed in (
            None,
            "",
            42,
            "12\n\n4",
            "12\x1b",
            "<i>12</i>",
            "12" * 20,
            "12 " + "x" * 33,
        ):
            with self.subTest(proposed=proposed):
                ask = Mock(return_value={"2": proposed})
                self.assertEqual(shorten(self.cues, ask), self.cues)
                self.assertEqual(ask.call_count, 2)

    def test_protect_times_decimals_and_percentages(self) -> None:
        cue = parse_srt(f"9\n{TIMING}\nAt 12:30 it rose 2.5%", 17)[0]
        self.assertIsNone(cue.check("12:30 up 2.5%"))
        for change in ("12:30 up 2.5", "12:35 up 2.5%", "2.5% by 12:30"):
            self.assertIsNotNone(cue.check(change))

    def test_unicode_budgets_and_zero_budget_cues(self) -> None:
        ask = Mock(return_value={"8": "快走"})
        draft = shorten(parse_srt(f"8\n{TIMING}\n现在请快走", 2), ask)
        self.assertEqual(draft[0].text, "快走")
        ask.reset_mock()
        short = parse_srt("1\n00:00:00,100 --> 00:00:00,120\nHi!", 17)
        self.assertEqual(shorten(short, ask), short)
        ask.assert_not_called()

    def test_sends_nothing_when_no_edits_or_too_many(self) -> None:
        ask = Mock()
        self.assertEqual(shorten(self.cues[:1], ask), self.cues[:1])
        source = "\n\n".join(f"{i}\n{TIMING}\nToo fast" for i in range(13))
        for text in (source, f"1\n{TIMING}\n" + "x" * 3001):
            with self.assertRaises(ValueError):
                shorten(parse_srt(text, 1), ask)
        ask.assert_not_called()


@patch.dict(os.environ, {"SUBTITLE_API_KEY": "fixture"}, clear=True)
class AppTests(unittest.TestCase):
    def run_app(self, *args: str) -> str:
        output = io.StringIO()
        with (
            patch("sys.argv", ["app.py", *args]),
            redirect_stdout(output),
            redirect_stderr(output),
        ):
            main()
        return output.getvalue()

    @patch("app.httpx.post")
    def test_preview_and_demo_are_offline_even_with_key(self, post: Mock) -> None:
        self.assertIn("2 of 4", self.run_app(str(SAMPLE)))
        self.assertIn("Only 5 minutes left!", self.run_app("--demo"))
        post.assert_not_called()

    @patch("app.httpx.post")
    def test_no_key_or_existing_file_never_makes_a_request(self, post: Mock) -> None:
        with self.assertRaises(SystemExit):
            self.run_app(str(SAMPLE), "--suggest", str(SAMPLE))
        with (
            patch.dict(os.environ, {}, clear=True),
            self.assertRaisesRegex(ValueError, "SUBTITLE_API_KEY"),
        ):
            suggest({})
        post.assert_not_called()

    @patch("app.httpx.post")
    def test_configurable_chat_request_and_new_draft(self, post: Mock) -> None:
        os.environ.update(
            SUBTITLE_BASE_URL="https://chat.example/v1/",
            SUBTITLE_MODEL="test/model/chat",
        )
        edits = {"2": "Get to platform 12!", "3": "Just 5 minutes!"}
        post.return_value = httpx.Response(
            200,
            request=httpx.Request("POST", "https://chat.example"),
            json={
                "choices": [
                    {"finish_reason": "stop", "message": {"content": json.dumps(edits)}}
                ]
            },
        )
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "draft.srt"
            self.run_app(str(SAMPLE), "--suggest", str(output))
            draft = parse_srt(output.read_text(encoding="utf-8"), 17)
            self.assertFalse(any(c.too_fast for c in draft))
        post.assert_called_once()
        self.assertEqual(
            post.call_args.args[0], "https://chat.example/v1/chat/completions"
        )
        options = post.call_args.kwargs
        self.assertEqual(options["headers"]["Authorization"], "Bearer fixture")
        self.assertEqual(options["json"]["model"], "test/model/chat")
        self.assertEqual(options["timeout"], 30)
        sent = json.loads(options["json"]["messages"][1]["content"])
        self.assertEqual(set(sent), {"2", "3"})

    def test_default_request_uses_the_complete_model_id(self) -> None:
        def reply(request: httpx.Request) -> httpx.Response:
            self.assertEqual(
                str(request.url), "https://api.popnow.ai/v1/chat/completions"
            )
            body = json.loads(request.content)
            self.assertEqual(body["model"], "mistral/large-4.0/chat")
            self.assertEqual(body["response_format"], {"type": "json_object"})
            self.assertEqual(body["max_tokens"], 1024)
            return httpx.Response(
                200,
                request=request,
                json={
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {"content": '{"3": "Only 5 minutes!"}'},
                        }
                    ]
                },
            )

        with patch.object(httpx.HTTPTransport, "handle_request", side_effect=reply):
            self.assertEqual(
                suggest({"3": {"text": "5 minutes until departure", "max_chars": 20}}),
                {"3": "Only 5 minutes!"},
            )

    @patch("app.httpx.post")
    def test_network_errors_hide_request_details(self, post: Mock) -> None:
        post.side_effect = httpx.ReadTimeout("fixture")
        with self.assertRaisesRegex(ValueError, "Could not reach") as caught:
            suggest({})
        self.assertNotIn("fixture", str(caught.exception))
        post.assert_called_once()

    @patch("app.httpx.post")
    def test_incomplete_responses_do_not_write_a_draft(self, post: Mock) -> None:
        for code, body in (
            (429, {"error": "rejected"}),
            (200, {"error": "late failure"}),
            (
                200,
                {
                    "choices": [
                        {"finish_reason": "length", "message": {"content": "{}"}}
                    ]
                },
            ),
            (
                200,
                {"choices": [{"finish_reason": "stop", "message": {"content": "[]"}}]},
            ),
        ):
            with (
                self.subTest(code=code, body=body),
                tempfile.TemporaryDirectory() as tmp,
            ):
                output = Path(tmp) / "draft.srt"
                post.return_value = httpx.Response(
                    code,
                    request=httpx.Request("POST", "https://chat.example"),
                    json=body,
                )
                with self.assertRaises(SystemExit):
                    self.run_app(str(SAMPLE), "--suggest", str(output))
                self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
