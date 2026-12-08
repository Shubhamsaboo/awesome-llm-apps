"""Exercise the real Streamlit flow with the pinned Mem0 response contract.

Run with: python -m unittest test_memory_recall.py
Only provider/database clients are replaced; no credentials or services are used.
"""

import os
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from streamlit.testing.v1 import AppTest


APP = Path(__file__).with_name("llm_app_memory.py")


class MemoryRecallTests(unittest.TestCase):
    def setUp(self):
        self.memories = [{"id": "note-1", "memory": "Prefers vegetarian meals"}]
        self.version = "v1.0"
        self.memory = Mock()

        def results(**kwargs):
            # mem0ai 0.1.29 defaults to v1.0; v1.1 uses the results envelope.
            if self.version == "v1.1":
                return {"results": list(self.memories)}
            return list(self.memories)

        self.memory.search.side_effect = results
        self.memory.get_all.side_effect = results

        def from_config(config):
            self.version = config.get("version", "v1.0")
            return self.memory

        mem0 = ModuleType("mem0")
        mem0.Memory = SimpleNamespace(from_config=from_config)
        self.client = Mock()
        self.client.chat.completions.create.return_value = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="Try lentil soup."))]
        )
        openai = ModuleType("openai")
        openai.OpenAI = Mock(return_value=self.client)
        self.modules = patch.dict(sys.modules, {"mem0": mem0, "openai": openai})
        self.modules.start()
        self.addCleanup(self.modules.stop)
        self.environment = patch.dict(os.environ)
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def app(self):
        app = AppTest.from_file(str(APP)).run()
        app.text_input[0].input("test-key").run()
        app.text_input[1].input("alice")
        return app

    def test_recalled_memories_reach_the_chat_prompt(self):
        app = self.app()
        app.text_input[2].input("Suggest dinner")
        app.button[0].click().run()
        self.assertEqual(len(app.exception), 0)
        messages = self.client.chat.completions.create.call_args.kwargs["messages"]
        self.assertIn("- Prefers vegetarian meals\n", messages[1]["content"])
        self.memory.search.assert_called_once_with(query="Suggest dinner", user_id="alice")
        self.memory.add.assert_called_once_with("Try lentil soup.", user_id="alice")

    def test_view_memory_shows_the_same_stored_notes(self):
        app = self.app()
        app.button[1].click().run()
        self.assertEqual(len(app.exception), 0)
        self.assertTrue(any("Prefers vegetarian meals" in item.value for item in app.markdown))
        self.memory.get_all.assert_called_once_with(user_id="alice")
        self.client.chat.completions.create.assert_not_called()

    def test_a_new_user_can_chat_with_an_empty_memory(self):
        self.memories = []
        app = self.app()
        app.text_input[2].input("Suggest dinner")
        app.button[0].click().run()
        self.assertEqual(len(app.exception), 0)
        self.client.chat.completions.create.assert_called_once()
        self.assertTrue(any("Try lentil soup." in item.value for item in app.markdown))


if __name__ == "__main__":
    unittest.main()
