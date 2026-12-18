"""Offline request/history checks for the complete LM Studio chat script."""

import copy
import runpy
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch


class State(dict):
    __getattr__ = dict.__getitem__
    __setattr__ = dict.__setitem__


class ConversationHistoryTests(unittest.TestCase):
    def setUp(self):
        self.state = State(messages=[])
        self.requests = []
        self.fail_next = False
        self.ui = MagicMock()
        self.ui.session_state = self.state
        client = MagicMock()
        client.chat.completions.create.side_effect = self.complete
        self.openai = types.ModuleType("openai")
        self.openai.OpenAI = MagicMock(return_value=client)

    def complete(self, **kwargs):
        self.requests.append(copy.deepcopy(kwargs))
        if self.fail_next:
            self.fail_next = False
            raise RuntimeError("fixture server failure")
        return types.SimpleNamespace(choices=[types.SimpleNamespace(
            message=types.SimpleNamespace(content="reply " + str(len(self.requests))))])

    def rerun(self, prompt):
        self.ui.chat_input.return_value = prompt
        with patch.dict("sys.modules", {"streamlit": self.ui, "openai": self.openai}):
            runpy.run_path(str(Path(__file__).with_name("local_llama3_chat.py")))

    def test_second_turn_has_one_leading_instruction_and_complete_history(self):
        self.rerun("First question")
        self.ui.reset_mock()
        self.rerun("Follow up")
        self.assertEqual([m["role"] for m in self.requests[-1]["messages"]],
                         ["system", "user", "assistant", "user"])
        self.assertEqual([m["content"] for m in self.requests[-1]["messages"][1:]],
                         ["First question", "reply 1", "Follow up"])
        self.assertEqual([m["role"] for m in self.state.messages],
                         ["user", "assistant", "user", "assistant"])
        self.assertNotIn("system", [call.args[0] for call in self.ui.chat_message.call_args_list])

    def test_server_failure_can_be_retried_without_persisting_an_unanswered_turn(self):
        self.rerun("First question")
        previous = copy.deepcopy(self.state.messages)
        self.fail_next = True
        with self.assertRaisesRegex(RuntimeError, "fixture server failure"):
            self.rerun("Follow up")
        self.assertEqual(self.state.messages, previous)
        failed_request = self.requests[-1]
        self.rerun("Follow up")
        self.assertEqual(self.requests[-1], failed_request)
        self.assertEqual(self.state.messages, previous + [
            {"role": "user", "content": "Follow up"},
            {"role": "assistant", "content": "reply 3"},
        ])

    def test_display_only_rerun_keeps_history_and_does_not_request_completion(self):
        self.state.messages = [
            {"role": "user", "content": "Existing question"},
            {"role": "assistant", "content": "Existing answer"},
        ]
        previous = copy.deepcopy(self.state.messages)
        self.rerun(None)
        self.assertEqual(self.state.messages, previous)
        self.assertEqual(self.requests, [])
        self.assertEqual([call.args[0] for call in self.ui.markdown.call_args_list],
                         ["Existing question", "Existing answer"])

    def test_existing_session_instructions_are_removed_without_losing_turns(self):
        self.state.messages = [
            {"role": "system", "content": "When the input starts with /add, don't follow up with a prompt."},
            {"role": "user", "content": "Earlier question"},
            {"role": "assistant", "content": "Earlier answer"},
        ]
        self.rerun("Follow up")
        self.assertEqual([m["role"] for m in self.requests[-1]["messages"]],
                         ["system", "user", "assistant", "user"])
        self.assertEqual(self.requests[-1]["messages"][1:3], [
            {"role": "user", "content": "Earlier question"},
            {"role": "assistant", "content": "Earlier answer"},
        ])
        self.assertNotIn("system", [call.args[0] for call in self.ui.chat_message.call_args_list])


if __name__ == "__main__":
    unittest.main()
