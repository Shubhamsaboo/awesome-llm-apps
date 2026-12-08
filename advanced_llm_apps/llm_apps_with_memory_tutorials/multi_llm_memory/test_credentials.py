"""Offline UI checks for the keys passed to Mem0 and the chat providers."""

import os
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import httpx
from openai import OpenAI as RealOpenAI
from streamlit.testing.v1 import AppTest


APP = Path(__file__).with_name("multi_llm_memory.py")


class CredentialTests(unittest.TestCase):
    def setUp(self):
        self.memory_keys = []
        self.memory = Mock()
        self.memory.search.return_value = []
        answer = SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content="Offline answer")
        )])
        self.openai_client = Mock()
        self.openai_client.chat.completions.create.return_value = answer
        self.openai_factory = Mock(return_value=self.openai_client)
        self.completion = Mock(return_value=answer)

        def validate_openai_key(config):
            # Mem0 0.1.29's OpenAI LLM/embedder use config.api_key or the
            # environment. Let the real OpenAI constructor validate that key.
            key = config.get("config", {}).get("api_key") or os.getenv("OPENAI_API_KEY")
            with httpx.Client(trust_env=False) as http_client:
                with RealOpenAI(api_key=key, http_client=http_client) as client:
                    self.memory_keys.append(client.api_key)

        def from_config(config):
            llm = config.get("llm", {})
            if llm.get("provider", "openai") == "openai":
                validate_openai_key(llm)
            validate_openai_key(config.get("embedder", {}))
            return self.memory

        memory_module = ModuleType("mem0")
        memory_module.Memory = SimpleNamespace(from_config=from_config)
        completion_module = ModuleType("litellm")
        completion_module.completion = self.completion
        imports = patch.dict(sys.modules, {"mem0": memory_module, "litellm": completion_module})
        imports.start()
        self.addCleanup(imports.stop)
        openai = patch("openai.OpenAI", self.openai_factory)
        openai.start()
        self.addCleanup(openai.stop)
        environment = patch.dict(os.environ, clear=True)
        environment.start()
        self.addCleanup(environment.stop)

    def app(self):
        app = AppTest.from_file(str(APP)).run()
        app.text_input[0].input("user-openai-key")
        app.text_input[1].input("user-anthropic-key").run()
        self.assertEqual(len(app.exception), 0)
        return app

    def ask(self, app):
        next(x for x in app.text_input if x.label == "Enter your Username").input("customer")
        next(x for x in app.text_input if x.label == "Ask the LLM").input("Remember my preferences")
        app.button[0].click().run()
        self.assertEqual(len(app.exception), 0)
        self.assertTrue(any("Offline answer" in x.value for x in app.markdown))

    def test_memory_uses_entered_openai_key_without_server_environment(self):
        app = self.app()
        self.ask(app)
        self.assertTrue(self.memory_keys)
        self.assertEqual(set(self.memory_keys), {"user-openai-key"})
        self.memory.add.assert_called_once_with("Offline answer", user_id="customer")

    def test_claude_path_has_embedding_credentials_and_an_explicit_request_key(self):
        app = self.app()
        app.radio[0].set_value(app.radio[0].options[1]).run()
        self.assertEqual(len(app.exception), 0)
        self.ask(app)
        self.assertEqual(set(self.memory_keys), {"user-openai-key"})
        self.completion.assert_called_once()
        self.assertEqual(self.completion.call_args.kwargs["api_key"], "user-anthropic-key")
        self.assertNotIn("ANTHROPIC_API_KEY", os.environ)

    def test_user_keys_do_not_replace_process_credentials(self):
        os.environ["OPENAI_API_KEY"] = "server-openai-key"
        os.environ["ANTHROPIC_API_KEY"] = "server-anthropic-key"
        self.app()
        self.assertEqual(os.environ["ANTHROPIC_API_KEY"], "server-anthropic-key")
        self.assertEqual(os.environ["OPENAI_API_KEY"], "server-openai-key")
        self.assertEqual(set(self.memory_keys), {"user-openai-key"})

    def test_openai_chat_keeps_the_existing_explicit_key_behavior(self):
        os.environ["OPENAI_API_KEY"] = "server-openai-key"
        app = self.app()
        self.ask(app)
        self.openai_factory.assert_called_with(api_key="user-openai-key")
        self.openai_client.chat.completions.create.assert_called_once()
        self.completion.assert_not_called()


if __name__ == "__main__":
    unittest.main()
