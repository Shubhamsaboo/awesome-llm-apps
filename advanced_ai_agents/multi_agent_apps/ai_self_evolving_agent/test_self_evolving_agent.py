import importlib.util
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch


with patch.dict(os.environ, {"LITELLM_LOCAL_MODEL_COST_MAP": "True"}):
    from evoagentx.models import LiteLLM


APP_DIR = Path(__file__).resolve().parent
SCRIPT_PATH = APP_DIR / "ai_Self-Evolving_agent.py"


def _load_app(script_path=SCRIPT_PATH, anthropic_model=None, openai_model=None):
    assert script_path.exists(), f"Expected application script at {script_path}"
    environment = {
        "OPENAI_API_KEY": "test-key",
        "ANTHROPIC_API_KEY": "test-key",
        "LITELLM_LOCAL_MODEL_COST_MAP": "True",
    }
    if anthropic_model is not None:
        environment["ANTHROPIC_MODEL"] = anthropic_model
    if openai_model is not None:
        environment["OPENAI_MODEL"] = openai_model

    module_name = f"self_evolving_agent_{id(script_path)}_{anthropic_model}_{openai_model}"
    spec = importlib.util.spec_from_file_location(module_name, script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    with patch.dict(os.environ, environment, clear=True), \
            patch("dotenv.load_dotenv", return_value=False):
        spec.loader.exec_module(module)
    return module


class SelfEvolvingAgentTests(unittest.TestCase):
    def _run_main(self, anthropic_model=None, openai_model=None, script_path=SCRIPT_PATH):
        module = _load_app(
            script_path=script_path,
            anthropic_model=anthropic_model,
            openai_model=openai_model,
        )
        captured = {}

        class FakeGraph:
            def display(self):
                return None

        class FakeOpenAILLM:
            def __init__(self, config):
                self.config = config
                captured["openai_config"] = config

        class FakeWorkFlowGenerator:
            def __init__(self, llm):
                self.llm = llm
                captured["openai_model"] = llm.config.model

            def generate_workflow(self, goal):
                return FakeGraph()

        class FakeAgentManager:
            def add_agents_from_workflow(self, workflow_graph, llm_config):
                return None

        class FakeWorkFlow:
            def __init__(self, graph, agent_manager, llm):
                pass

            def execute(self):
                return "generated code"

        class FakeCodeVerification:
            def execute(self, llm, inputs):
                captured["llm"] = llm
                return types.SimpleNamespace(
                    verified_code="```html\n<html><body>Tetris</body></html>\n```"
                )

        class UnexpectedCodeExtraction:
            def __init__(self):
                raise AssertionError("CodeExtraction should not run for one HTML block")

        with tempfile.TemporaryDirectory() as temp_dir, \
                patch.object(module, "OpenAILLM", FakeOpenAILLM), \
                patch.object(module, "WorkFlowGenerator", FakeWorkFlowGenerator), \
                patch.object(module, "AgentManager", FakeAgentManager), \
                patch.object(module, "WorkFlow", FakeWorkFlow), \
                patch.object(module, "CodeVerification", FakeCodeVerification), \
                patch.object(module, "CodeExtraction", UnexpectedCodeExtraction):
            original_cwd = os.getcwd()
            try:
                os.chdir(temp_dir)
                with patch.dict(os.environ, {
                    "OPENAI_API_KEY": "test-key",
                    "ANTHROPIC_API_KEY": "test-key",
                    "LITELLM_LOCAL_MODEL_COST_MAP": "True",
                }, clear=True):
                    module.main()
            finally:
                os.chdir(original_cwd)

            output_path = Path(temp_dir) / "examples/output/tetris_game/index.html"
            self.assertTrue(output_path.is_file())
            self.assertIn("Tetris", output_path.read_text())

        return captured

    def test_default_model_config_and_html_output(self):
        captured = self._run_main()
        verification_llm = captured["llm"]

        self.assertIsInstance(verification_llm, LiteLLM)
        self.assertEqual(captured["openai_model"], "gpt-6-luna")
        self.assertEqual(captured["openai_config"].max_completion_tokens, 16000)
        self.assertIsNone(captured["openai_config"].max_tokens)
        self.assertEqual(
            verification_llm.config.model,
            "anthropic/claude-sonnet-5-6",
        )
        self.assertIsNone(verification_llm.config.temperature)
        self.assertIsNone(verification_llm.config.top_p)

    def test_litellm_request_omits_sampling_parameters(self):
        verification_llm = self._run_main()["llm"]
        captured_kwargs = {}

        def fake_completion(**kwargs):
            captured_kwargs.update(kwargs)
            delta = types.SimpleNamespace(content="verified", tool_calls=None)
            return [types.SimpleNamespace(choices=[types.SimpleNamespace(delta=delta)])]

        with patch.dict(os.environ, {
                "OPENAI_API_KEY": "test-key",
                "ANTHROPIC_API_KEY": "test-key",
                "LITELLM_LOCAL_MODEL_COST_MAP": "True",
            }, clear=True), patch(
                "evoagentx.models.litellm_model.completion",
                side_effect=fake_completion,
            ):
                verification_llm.single_generate(
                    messages=[{"role": "user", "content": "verify"}]
                )

        self.assertEqual(captured_kwargs["model"], "anthropic/claude-sonnet-5-6")
        self.assertEqual(captured_kwargs["max_tokens"], 64000)
        self.assertNotIn("temperature", captured_kwargs)
        self.assertNotIn("top_p", captured_kwargs)
        self.assertNotIn("top_k", captured_kwargs)

    def test_anthropic_model_override_reaches_config(self):
        verification_llm = self._run_main(
            anthropic_model="anthropic/claude-opus-5-5"
        )["llm"]

        self.assertEqual(
            verification_llm.config.model,
            "anthropic/claude-opus-5-5",
        )

    def test_empty_anthropic_model_uses_default(self):
        verification_llm = self._run_main(anthropic_model="   ")["llm"]

        self.assertEqual(
            verification_llm.config.model,
            "anthropic/claude-sonnet-5-6",
        )

    def test_bare_anthropic_model_gets_provider_prefix(self):
        verification_llm = self._run_main(
            anthropic_model="claude-opus-5-5"
        )["llm"]

        self.assertEqual(
            verification_llm.config.model,
            "anthropic/claude-opus-5-5",
        )

    def test_openai_model_override_reaches_workflow_generator(self):
        captured = self._run_main(openai_model="gpt-test-model")

        self.assertEqual(captured["openai_model"], "gpt-test-model")

    def test_empty_openai_model_uses_default(self):
        captured = self._run_main(openai_model="   ")

        self.assertEqual(captured["openai_model"], "gpt-6-luna")

    def test_openai_llm_request_uses_max_completion_tokens(self):
        import json
        import httpx
        from evoagentx.models import OpenAILLM

        captured_body = {}

        def handler(request):
            captured_body.update(json.loads(request.content))
            return httpx.Response(
                200,
                json={
                    "id": "chatcmpl-offline",
                    "object": "chat.completion",
                    "created": 1,
                    "model": "gpt-6-luna",
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": "ok"},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
                },
            )

        openai_config = self._run_main()["openai_config"]
        openai_config.stream = False
        openai_llm = OpenAILLM(config=openai_config)
        with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
            openai_llm.ensure_client()._client = http_client
            openai_llm.single_generate(messages=[{"role": "user", "content": "hi"}])

        self.assertEqual(captured_body["model"], "gpt-6-luna")
        self.assertEqual(captured_body["max_completion_tokens"], 16000)
        self.assertNotIn("max_tokens", captured_body)


if __name__ == "__main__":
    unittest.main()
