import os
import unittest
from types import SimpleNamespace
from unittest import mock

import litellm
from streamlit.testing.v1 import AppTest

APP_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "multi_llm_memory.py")


class MultiLLMMemoryTest(unittest.TestCase):
    def run_app(self, model=None):
        requests = []

        def fake_completion(*args, **kwargs):
            requests.append(kwargs.copy())
            message = SimpleNamespace(content="MOCK ANSWER")
            return SimpleNamespace(choices=[SimpleNamespace(message=message)])

        memory = mock.MagicMock()
        memory.search.return_value = {"results": []}

        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": ""}):
            os.environ.pop("ANTHROPIC_MODEL", None)
            if model is not None:
                os.environ["ANTHROPIC_MODEL"] = model
            with (
                mock.patch("mem0.Memory.from_config", return_value=memory),
                mock.patch("litellm.completion", side_effect=fake_completion),
            ):
                app = AppTest.from_file(APP_PATH, default_timeout=30)
                app.run()
                app.text_input[0].set_value("openai-key")
                app.text_input[1].set_value("anthropic-key")
                app.run()
                app.sidebar.radio[0].set_value("Anthropic Claude")
                app.text_input[3].set_value("hello")
                app.run()
                app.button[0].click()
                app.run()
        self.assertFalse(app.exception, app.exception)
        self.assertIn("Answer:  MOCK ANSWER", [m.value for m in app.markdown])
        return requests

    def test_default_model_is_current(self):
        requests = self.run_app()
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0]["model"], "claude-sonnet-5-5")
        # The id must be one litellm can route to a provider.
        litellm.get_llm_provider(requests[0]["model"])

    def test_model_override(self):
        requests = self.run_app("claude-haiku-5-5")
        self.assertEqual(requests[0]["model"], "claude-haiku-5-5")


if __name__ == "__main__":
    unittest.main()
