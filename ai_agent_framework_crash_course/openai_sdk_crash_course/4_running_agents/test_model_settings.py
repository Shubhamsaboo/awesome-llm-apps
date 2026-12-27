"""Offline checks for model settings: python -m unittest test_model_settings."""

import asyncio
import importlib.util
import os
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from agents import ModelSettings

HERE = Path(__file__).resolve().parent


def load(name, relative_path, env=None):
    """Import a tutorial file by path (its folder name is not a valid module name)."""
    spec = importlib.util.spec_from_file_location(name, HERE / relative_path)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test-offline", **(env or {})}):
        spec.loader.exec_module(module)
    return module


def load_run_configuration(model=None):
    env = {} if model is None else {"OPENAI_MODEL": model}
    with patch.dict(os.environ):
        os.environ.pop("OPENAI_MODEL", None)
        return load("run_configuration_agent", "4_3_run_configuration/agent.py", env)


MODULES = {
    "4_3_run_configuration/agent.py": load_run_configuration(),
    "agent_runner.py": load("agent_runner_app", "agent_runner.py"),
}
LUNA_IDS = ("gpt-6-luna", "gpt-6-luna-2026-11-05", "GPT-6-Luna", " gpt-6-luna ")
REASONING_ONLY_IDS = ("gpt-6.2-sol", "gpt-5.6-sol", "gpt-6.1-luna", "my-gpt-6-luna", "")


class BuildModelSettingsTests(unittest.TestCase):
    def test_luna_disables_reasoning_and_keeps_sampling(self):
        for path, module in MODULES.items():
            for model in LUNA_IDS:
                with self.subTest(path=path, model=model):
                    self.assertTrue(module.supports_sampling_settings(model))
                    settings = module.build_model_settings(model, 0.1, 0.9)
                    self.assertEqual(settings.reasoning.effort, "none")
                    self.assertEqual(settings.temperature, 0.1)
                    self.assertEqual(settings.top_p, 0.9)

    def test_zero_valued_sampling_settings_are_still_sent_to_luna(self):
        for path, module in MODULES.items():
            with self.subTest(path=path):
                settings = module.build_model_settings("gpt-6-luna", 0.0, 0.0)
                self.assertEqual((settings.temperature, settings.top_p), (0.0, 0.0))
                self.assertEqual(settings.reasoning.effort, "none")

    def test_reasoning_only_models_get_no_sampling_or_reasoning_override(self):
        # gpt-6.2-sol rejects temperature, top_p and reasoning effort "none".
        for path, module in MODULES.items():
            for model in REASONING_ONLY_IDS:
                with self.subTest(path=path, model=model):
                    self.assertFalse(module.supports_sampling_settings(model))
                    self.assertEqual(module.build_model_settings(model, 0.1, 0.9), ModelSettings())

    def test_every_model_offered_in_the_app_gets_valid_settings(self):
        source = (HERE / "agent_runner.py").read_text()
        self.assertIn('["gpt-6-luna", "gpt-6.2-sol", "gpt-5.6-sol"]', source)
        runner = MODULES["agent_runner.py"]
        self.assertEqual(runner.build_model_settings("gpt-6-luna", 0.7, 1.0).reasoning.effort, "none")
        for model in ("gpt-6.2-sol", "gpt-5.6-sol"):
            self.assertEqual(runner.build_model_settings(model, 0.7, 1.0), ModelSettings())

    def test_app_no_longer_builds_unconditional_sampling_settings(self):
        for path in MODULES:
            source = (HERE / path).read_text()
            self.assertEqual(source.count("ModelSettings("), 2, path)  # both inside the helper
            self.assertNotIn("ModelSettings(temperature", source.replace(" ", "").replace("\n", ""))


class RunConfigurationExampleTests(unittest.TestCase):
    def run_example(self, model):
        module = load_run_configuration(model)
        run = AsyncMock(return_value=SimpleNamespace(final_output="ok"))
        with patch.object(module.Runner, "run", run):
            self.assertEqual(asyncio.run(module.model_config_example()), "ok")
        return run.call_args.kwargs["run_config"]

    def test_default_example_runs_luna_with_reasoning_off(self):
        run_config = self.run_example(None)
        self.assertEqual(run_config.model, "gpt-6-luna")
        self.assertEqual(run_config.model_settings.reasoning.effort, "none")
        self.assertEqual(run_config.model_settings.temperature, 0.1)
        self.assertEqual(run_config.model_settings.top_p, 0.9)

    def test_blank_model_override_falls_back_to_luna(self):
        self.assertEqual(self.run_example("   ").model, "gpt-6-luna")

    def test_reasoning_only_override_drops_sampling_settings(self):
        run_config = self.run_example("gpt-6.2-sol")
        self.assertEqual(run_config.model, "gpt-6.2-sol")
        self.assertEqual(run_config.model_settings, ModelSettings())


if __name__ == "__main__":
    unittest.main()
