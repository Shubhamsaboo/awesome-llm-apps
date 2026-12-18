import runpy
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch


class SessionState(dict):
    __getattr__ = dict.__getitem__
    __setattr__ = dict.__setitem__


class ChatHistoryTests(unittest.TestCase):
    def run_chat(self, history, *, previous_user="alex", current_user="alex", response_error=False):
        ui = MagicMock()
        ui.session_state = SessionState(messages=list(history), previous_user_id=previous_user)
        ui.text_input.return_value = current_user
        ui.button.return_value = False
        ui.chat_input.return_value = "Explain the second option"
        memory_module = MagicMock()
        memory = memory_module.Memory.from_config.return_value
        memory.get_all.return_value = {"results": [{"memory": "Prefers short answers"}]}
        llm = MagicMock()
        llm.completion.return_value = iter([
            SimpleNamespace(choices=[SimpleNamespace(delta={"content": "Here is option two"})])
        ])
        if response_error:
            llm.completion.side_effect = RuntimeError("Ollama unavailable")
        with patch.dict(sys.modules, {"streamlit": ui, "mem0": memory_module, "litellm": llm}):
            runpy.run_path(str(Path(__file__).with_name("local_chatgpt_memory.py")), run_name="__main__")
        return llm.completion.call_args.kwargs["messages"], ui.session_state, memory

    def test_followup_keeps_prior_turns_and_current_message_in_order(self):
        history = [
            {"role": "user", "content": "Give me two dinner options"},
            {"role": "assistant", "content": "1. Pasta. 2. Lentil soup."},
        ]
        messages, state, _ = self.run_chat(history)
        self.assertEqual(messages[1:3], history)
        self.assertEqual(messages[3], {"role": "user", "content": "Explain the second option"})
        self.assertEqual(len(messages), 4)
        self.assertEqual(state.messages[-1]["content"], "Here is option two")

    def test_long_term_memory_remains_available_with_an_empty_chat_history(self):
        messages, _, memory = self.run_chat([])
        self.assertEqual(messages[0]["role"], "system")
        self.assertIn("Prefers short answers", messages[0]["content"])
        self.assertEqual(messages[1]["content"], "Explain the second option")
        self.assertEqual(len(messages), 2)
        memory.get_all.assert_called_once_with(user_id="alex")

    def test_switching_user_does_not_send_the_previous_users_turns(self):
        messages, _, memory = self.run_chat(
            [{"role": "user", "content": "Previous user's private question"}],
            current_user="sam",
        )
        self.assertEqual(len(messages), 2)
        self.assertNotIn("Previous user's private question", str(messages))
        self.assertIn("Memory context for sam", messages[0]["content"])
        memory.get_all.assert_called_once_with(user_id="sam")

    def test_long_chat_sends_only_ten_recent_messages_after_memory(self):
        history = [
            {"role": "user" if index % 2 == 0 else "assistant", "content": f"Message {index}"}
            for index in range(24)
        ]
        messages, state, _ = self.run_chat(history)
        self.assertEqual(messages[1:-1], history[-9:])
        self.assertEqual(messages[-1]["content"], "Explain the second option")
        self.assertEqual(len(messages), 11)
        self.assertIn("Prefers short answers", messages[0]["content"])
        self.assertEqual(state.messages[:24], history)

    def test_existing_error_apology_is_not_sent_as_assistant_context(self):
        apology = "I apologize, but I encountered an error generating the response."
        history = [
            {"role": "user", "content": "Give me two dinner options"},
            {"role": "assistant", "content": apology},
        ]
        messages, _, _ = self.run_chat(history)
        self.assertEqual(messages[1:-1], history[:1])
        self.assertNotIn(apology, str(messages))

    def test_failed_response_is_not_saved_in_chat_or_long_term_memory(self):
        _, state, memory = self.run_chat([], response_error=True)
        self.assertEqual(state.messages, [{"role": "user", "content": "Explain the second option"}])
        memory.add.assert_called_once_with("Explain the second option", user_id="alex")


if __name__ == "__main__":
    unittest.main()
