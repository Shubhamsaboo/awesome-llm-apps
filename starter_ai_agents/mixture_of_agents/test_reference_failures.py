"""Exercise the full Streamlit ensemble with offline provider boundaries."""

import os
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from streamlit.testing.v1 import AppTest


APP = Path(__file__).with_name("mixture-of-agents.py")
MODELS = [
    "Qwen/Qwen3.5-9B",
    "deepseek-ai/DeepSeek-V4.1-Flash",
    "MiniMaxAI/MiniMax-M3.1-Flash",
    "zai-org/GLM-5.3-Flash",
]
QUESTION = "Compare the options in French and include a short table."


class ReferenceFailureTests(unittest.TestCase):
    def setUp(self):
        self.failures = set()
        self.empty = set()

        async def create_reference(model, **kwargs):
            if model in self.failures:
                raise RuntimeError("Provider temporarily unavailable")
            content = None if model in self.empty else f"Answer from {model}"
            return SimpleNamespace(choices=[SimpleNamespace(
                message=SimpleNamespace(content=content)
            )])

        self.reference = AsyncMock(side_effect=create_reference)
        self.aggregate = Mock(return_value=[SimpleNamespace(choices=[
            SimpleNamespace(delta=SimpleNamespace(content="Final answer"))
        ])])
        module = ModuleType("together")
        module.AsyncTogether = Mock(return_value=SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=self.reference))
        ))
        module.Together = Mock(return_value=SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=self.aggregate))
        ))
        modules = patch.dict(sys.modules, {"together": module})
        modules.start()
        self.addCleanup(modules.stop)
        environment = patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop("TOGETHER_REFERENCE_MODELS", None)
        os.environ.pop("TOGETHER_AGGREGATOR_MODEL", None)

    def ask(self):
        app = AppTest.from_file(str(APP)).run()
        app.text_input[0].input("offline-key").run()
        app.text_input[1].input(QUESTION)
        app.button[0].click().run()
        return app

    def test_a_reference_failure_does_not_discard_other_answers(self):
        self.failures = {MODELS[0]}
        app = self.ask()
        self.assertEqual(len(app.exception), 0)
        self.aggregate.assert_called_once()
        self.assertEqual(len(app.warning), 1)
        content = self.aggregate.call_args.kwargs["messages"][-1]["content"]
        for model in MODELS[1:]:
            self.assertIn(f"Answer from {model}", content)
        self.assertNotIn(f"Answer from {MODELS[0]}", content)

    def test_configured_models_are_used_and_shown(self):
        os.environ["TOGETHER_REFERENCE_MODELS"] = " ref/a, ref/b, , ref/a "
        os.environ["TOGETHER_AGGREGATOR_MODEL"] = " final/model "
        app = self.ask()
        self.assertEqual(len(app.exception), 0)
        self.assertEqual([call.kwargs["model"] for call in self.reference.await_args_list],
                         ["ref/a", "ref/b"])
        self.assertEqual(self.aggregate.call_args.kwargs["model"], "final/model")
        sidebar = [item.value for item in app.sidebar.markdown]
        for model in ("ref/a", "ref/b", "final/model"):
            self.assertIn(model, sidebar)

    def test_no_aggregate_request_when_every_reference_fails(self):
        self.failures = set(MODELS)
        app = self.ask()
        self.assertEqual(len(app.exception), 0)
        self.assertEqual(len(app.error), 1)
        self.aggregate.assert_not_called()
        self.assertEqual(self.reference.await_count, 4)

    def test_empty_reference_content_is_excluded(self):
        self.empty = {MODELS[1]}
        app = self.ask()
        self.assertEqual(len(app.exception), 0)
        self.aggregate.assert_called_once()
        self.assertEqual(len(app.warning), 1)
        content = self.aggregate.call_args.kwargs["messages"][-1]["content"]
        self.assertNotIn(f"{MODELS[1]}:", content)

    def test_original_question_reaches_the_aggregator(self):
        app = self.ask()
        self.assertEqual(len(app.exception), 0)
        content = self.aggregate.call_args.kwargs["messages"][-1]["content"]
        self.assertIn(QUESTION, content)
        for model in MODELS:
            self.assertIn(f"{model}:\nAnswer from {model}", content)

    def test_successful_references_still_produce_one_final_answer(self):
        app = self.ask()
        self.assertEqual(len(app.exception), 0)
        self.assertEqual(len(app.warning), 0)
        self.assertEqual(self.reference.await_count, 4)
        self.aggregate.assert_called_once()
        self.assertTrue(any(element.value == "Final answer" for element in app.markdown))


if __name__ == "__main__":
    unittest.main()
