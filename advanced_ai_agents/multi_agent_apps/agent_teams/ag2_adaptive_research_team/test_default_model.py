"""Offline checks for the default OpenAI model (no API key, no network)."""

import unittest
from pathlib import Path
from unittest.mock import patch

from openai.resources.chat.completions import Completions
from openai.types.chat import ChatCompletion

import agents

HERE = Path(__file__).resolve().parent


def _completion(model: str) -> ChatCompletion:
    return ChatCompletion.model_validate(
        {
            "id": "chatcmpl-test",
            "object": "chat.completion",
            "created": 0,
            "model": model,
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "stop",
                    "message": {"role": "assistant", "content": '{"route": "local"}'},
                }
            ],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        }
    )


class DefaultModelTests(unittest.TestCase):
    def test_default_model_is_the_gpt_5_nano_replacement(self):
        self.assertEqual(agents.DEFAULT_MODEL, "gpt-6-luna")
        config = agents.make_llm_config(api_key="sk-test")
        self.assertEqual(config["config_list"][0]["model"], "gpt-6-luna")

    def test_agents_send_the_default_model(self):
        sent = []

        def fake_create(_self, **kwargs):
            sent.append(kwargs)
            return _completion(kwargs["model"])

        team = agents.build_agents(api_key="sk-test")
        self.assertEqual(set(team), {"triage", "local", "web", "verifier", "synthesizer"})
        with patch.object(Completions, "create", fake_create):
            for agent in team.values():
                reply = agent.generate_reply(messages=[{"role": "user", "content": "Where is the report?"}])
                self.assertIn("route", reply if isinstance(reply, str) else reply["content"])

        self.assertEqual(len(sent), 5)
        for kwargs in sent:
            self.assertEqual(kwargs["model"], "gpt-6-luna")
            self.assertFalse(kwargs.get("tools"))
            self.assertNotIn("temperature", kwargs)

    def test_sidebar_model_overrides_the_default(self):
        config = agents.make_llm_config(api_key="sk-test", model="gpt-6.1-terra")
        self.assertEqual(config["config_list"][0]["model"], "gpt-6.1-terra")

    def test_temperature_is_sent_only_when_given(self):
        self.assertNotIn("temperature", agents.make_llm_config(api_key="sk-test"))
        config = agents.make_llm_config(api_key="sk-test", model="gpt-4o", temperature=0.2)
        self.assertEqual(config["temperature"], 0.2)

    def test_readme_names_the_same_default(self):
        readme = (HERE / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"Default model used is `{agents.DEFAULT_MODEL}`", readme)
        self.assertNotIn("Default model used is `gpt-5-nano`", readme)


if __name__ == "__main__":
    unittest.main()
