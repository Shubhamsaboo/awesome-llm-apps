"""Offline regression tests for AI System Architect model configuration and DeepSeek V4 thinking mode."""

import contextlib
import importlib.util
import os
import sys
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch


APP_DIR = Path(__file__).resolve().parent


def _load_app_module():
    fake_st = ModuleType("streamlit")
    fake_st.expander = lambda *a, **kw: contextlib.nullcontext()
    fake_st.markdown = Mock()
    fake_st.caption = Mock()
    fake_st.error = Mock()
    fake_st.empty = Mock()

    fake_openai = ModuleType("openai")
    fake_openai.OpenAI = Mock()

    fake_dotenv = ModuleType("dotenv")
    fake_dotenv.load_dotenv = Mock()

    fake_agno = ModuleType("agno")
    fake_agno_agent = ModuleType("agno.agent")
    fake_agno_agent.Agent = Mock()
    fake_agno_run = ModuleType("agno.run")
    fake_agno_run_agent = ModuleType("agno.run.agent")
    fake_agno_run_agent.RunStatus = Mock()
    fake_agno_models = ModuleType("agno.models")
    fake_agno_anthropic = ModuleType("agno.models.anthropic")
    fake_agno_anthropic.Claude = Mock()

    stubs = {
        "streamlit": fake_st,
        "openai": fake_openai,
        "dotenv": fake_dotenv,
        "agno": fake_agno,
        "agno.agent": fake_agno_agent,
        "agno.run": fake_agno_run,
        "agno.run.agent": fake_agno_run_agent,
        "agno.models": fake_agno_models,
        "agno.models.anthropic": fake_agno_anthropic,
    }

    with patch.dict(sys.modules, stubs):
        spec = importlib.util.spec_from_file_location(
            "ai_system_architect_r1_test_target", APP_DIR / "ai_system_architect_r1.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module, fake_st, fake_openai, fake_agno_anthropic


class SystemArchitectModelTests(unittest.TestCase):
    def test_no_discontinued_deepseek_reasoner_in_source(self):
        source = (APP_DIR / "ai_system_architect_r1.py").read_text(encoding="utf-8")
        self.assertNotIn("deepseek-reasoner", source)

    def test_defaults_and_env_overrides(self):
        mod, _, _, _ = _load_app_module()
        with patch.dict(os.environ, {}, clear=False):
            for key in ("DEEPSEEK_MODEL", "CLAUDE_MODEL", "ANTHROPIC_MODEL"):
                os.environ.pop(key, None)
            self.assertEqual(mod.get_deepseek_model(), "deepseek-v4-pro")
            self.assertEqual(mod.get_claude_model(), "claude-sonnet-5-6")

        with patch.dict(
            os.environ,
            {"DEEPSEEK_MODEL": " deepseek-flash ", "CLAUDE_MODEL": " claude-opus-5-6 "},
        ):
            self.assertEqual(mod.get_deepseek_model(), "deepseek-flash")
            self.assertEqual(mod.get_claude_model(), "claude-opus-5-6")

        with patch.dict(os.environ, {"ANTHROPIC_MODEL": "claude-sonnet-5-6"}, clear=False):
            os.environ.pop("CLAUDE_MODEL", None)
            self.assertEqual(mod.get_claude_model(), "claude-sonnet-5-6")

    def test_deepseek_call_passes_configured_model_and_thinking_mode(self):
        mod, fake_st, fake_openai, fake_agno_anthropic = _load_app_module()
        fake_create = Mock(
            return_value=SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        finish_reason='stop',
                        message=SimpleNamespace(
                            reasoning_content="step-by-step reasoning",
                            content='{"architecture_decision": {}}',
                        )
                    )
                ]
            )
        )
        fake_openai.OpenAI.return_value = SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=fake_create))
        )

        with patch.dict(
            os.environ,
            {"DEEPSEEK_MODEL": "deepseek-flash", "CLAUDE_MODEL": "claude-sonnet-5-6"},
        ):
            chain = mod.ModelChain("ds-key", "ant-key")
            reasoning, content = chain.get_deepseek_reasoning("Design a SaaS app")

        self.assertEqual(reasoning, "step-by-step reasoning")
        self.assertEqual(content, '{"architecture_decision": {}}')
        call_kwargs = fake_create.call_args.kwargs
        self.assertEqual(call_kwargs["model"], "deepseek-flash")
        self.assertEqual(call_kwargs["extra_body"], {"thinking": {"type": "enabled"}})
        self.assertEqual(fake_agno_anthropic.Claude.call_args.kwargs["id"], "claude-sonnet-5-6")
        fake_st.error.assert_not_called()

    def test_deepseek_handles_missing_reasoning_and_errors(self):
        mod, fake_st, fake_openai, _ = _load_app_module()
        fake_create = Mock(
            return_value=SimpleNamespace(
                choices=[SimpleNamespace(finish_reason='stop', message=SimpleNamespace(content='{"ok": true}'))]
            )
        )
        fake_openai.OpenAI.return_value = SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=fake_create))
        )
        chain = mod.ModelChain("ds-key", "ant-key")
        reasoning, content = chain.get_deepseek_reasoning("Design a cache")
        self.assertEqual(reasoning, "")
        self.assertEqual(content, '{"ok": true}')

        fake_create.side_effect = RuntimeError("network down")
        self.assertEqual(chain.get_deepseek_reasoning("Design a cache"), ("", ""))
        fake_st.error.assert_called_once()


if __name__ == "__main__":
    unittest.main()
