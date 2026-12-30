"""Offline checks for the Chat Completions payload: python -m unittest test_openai_llm."""

import asyncio
import os
import tempfile
import unittest
import warnings
from pathlib import Path
from unittest.mock import patch

import yaml
from mcp_agent.agents.agent import Agent
from mcp_agent.config import OpenAISettings, Settings
from mcp_agent.core.context import Context
from mcp_agent.executor.executor import AsyncioExecutor
from mcp_agent.workflows.llm.augmented_llm import RequestParams
from mcp_agent.workflows.llm.augmented_llm_openai import OpenAIAugmentedLLM

import openai_llm
from openai_llm import BrowserOpenAIAugmentedLLM

APP_DIR = Path(__file__).resolve().parent
CONFIG = yaml.safe_load((APP_DIR / "mcp_agent.config.yaml").read_text())
_ORIGINAL_CWD = os.getcwd()
_SCRATCH = tempfile.TemporaryDirectory()


def setUpModule():
    # mcp-agent builds a process-global context from the mcp_agent.config.yaml in
    # the working directory, which would write log files next to the app.
    os.chdir(_SCRATCH.name)


def tearDownModule():
    os.chdir(_ORIGINAL_CWD)
    _SCRATCH.cleanup()


def first_request_payload(llm_class=BrowserOpenAIAugmentedLLM, env=None, **openai_settings):
    """Return the first payload the LLM hands to the OpenAI completion task."""

    async def run():
        settings = Settings(openai=OpenAISettings(api_key="sk-test-offline", **openai_settings))
        context = Context(config=settings, executor=AsyncioExecutor())
        # Give the agent this context explicitly; otherwise mcp-agent builds a
        # process-global one from mcp_agent.config.yaml and reuses it across tests.
        agent = Agent(name="browser", instruction="Browse.", server_names=[], context=context)
        llm = llm_class(agent=agent, context=context)
        payloads = []

        execute = context.executor.execute

        async def capture(task, *args, **kwargs):
            payload = getattr(args[0], "payload", None) if args else None
            if payload is None:  # agent start-up tasks, not a completion request
                return await execute(task, *args, **kwargs)
            payloads.append(payload)
            return RuntimeError("stop after the first request")

        context.executor.execute = capture
        # Same request parameters as main.py.
        await llm.generate_str(
            message="Go to example.com",
            request_params=RequestParams(use_history=True, maxTokens=10000),
        )
        return payloads[0]

    with patch.dict(os.environ, env or {}, clear=True), warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return asyncio.run(asyncio.wait_for(run(), timeout=30))


class ModelDetectionTests(unittest.TestCase):
    def test_gpt6_ids(self):
        for model in ("gpt-6-luna", "gpt-6-luna-2026-11-05", "GPT-6-Luna", " gpt-6.2-sol ", "gpt-6.3-astra"):
            with self.subTest(model=model):
                self.assertTrue(openai_llm.is_gpt6_model(model))

    def test_non_gpt6_and_malformed_ids(self):
        for model in ("llama3.2", "gpt-4o", "gpt-5.6-sol", "my-gpt-6-luna", "", None, 6):
            with self.subTest(model=model):
                self.assertFalse(openai_llm.is_gpt6_model(model))


class RequestPayloadTests(unittest.TestCase):
    def test_shipped_config_pairs_luna_with_reasoning_disabled(self):
        self.assertEqual(CONFIG["openai"], {"default_model": "gpt-6-luna", "reasoning_effort": "none"})

    def test_shipped_config_lets_luna_call_tools(self):
        payload = first_request_payload(**CONFIG["openai"])
        self.assertEqual(payload["model"], "gpt-6-luna")
        self.assertEqual(payload["reasoning_effort"], "none")
        self.assertEqual(payload["max_completion_tokens"], 10000)
        self.assertIn("tools", payload)
        for rejected in ("max_tokens", "temperature", "top_p"):
            self.assertNotIn(rejected, payload)

    def test_stock_mcp_agent_llm_sends_the_request_luna_rejects(self):
        # Documents why the subclass exists; fails if mcp-agent learns about GPT-6.
        payload = first_request_payload(OpenAIAugmentedLLM, **CONFIG["openai"])
        self.assertNotIn("reasoning_effort", payload)
        self.assertIn("max_tokens", payload)

    def test_configured_effort_is_sent_for_other_gpt6_models(self):
        # gpt-6.2-sol rejects "none", so users set another effort alongside the model.
        for effort in ("low", "medium", "high"):
            with self.subTest(effort=effort):
                payload = first_request_payload(default_model="gpt-6.2-sol", reasoning_effort=effort)
                self.assertEqual(payload["reasoning_effort"], effort)
                self.assertEqual(payload["max_completion_tokens"], 10000)
                self.assertNotIn("max_tokens", payload)

    def test_environment_effort_is_honored(self):
        payload = first_request_payload(
            default_model="gpt-6.2-sol", env={"OPENAI_REASONING_EFFORT": "high"}
        )
        self.assertEqual(payload["reasoning_effort"], "high")

    def test_local_and_legacy_models_are_sent_unchanged(self):
        # Even with the shipped "none" effort left in place (the Ollama setup).
        for model in ("llama3.2", "gpt-4o"):
            with self.subTest(model=model):
                payload = first_request_payload(default_model=model, reasoning_effort="none")
                stock = first_request_payload(OpenAIAugmentedLLM, default_model=model)
                self.assertEqual(payload, stock)
                self.assertEqual(payload["max_tokens"], 10000)
                self.assertNotIn("reasoning_effort", payload)

    def test_existing_reasoning_models_are_sent_unchanged(self):
        payload = first_request_payload(default_model="gpt-5.1")
        self.assertEqual(payload, first_request_payload(OpenAIAugmentedLLM, default_model="gpt-5.1"))

    def test_main_attaches_the_gpt6_aware_llm(self):
        source = (APP_DIR / "main.py").read_text()
        self.assertIn("attach_llm(BrowserOpenAIAugmentedLLM)", source)
        self.assertNotIn("attach_llm(OpenAIAugmentedLLM)", source)


if __name__ == "__main__":
    unittest.main()
