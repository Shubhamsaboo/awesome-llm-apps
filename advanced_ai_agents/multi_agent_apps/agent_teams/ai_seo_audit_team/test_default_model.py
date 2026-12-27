"""Offline regression tests for the AI SEO Audit Team model configuration."""

from __future__ import annotations

import importlib.util
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from google.adk.agents import LlmAgent
from google.adk.tools.agent_tool import AgentTool

APP_DIR = Path(__file__).resolve().parent
DEFAULT_MODEL = "gemini-3.5-flash-lite"


def _load_agent_module(module_name: str):
    spec = importlib.util.spec_from_file_location(module_name, APP_DIR / "agent.py")
    if spec is None or spec.loader is None:
        raise ImportError("Could not load agent.py")

    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _llm_agents(root_agent):
    found = []
    visited = set()

    def walk(agent):
        if id(agent) in visited:
            return
        visited.add(id(agent))

        if isinstance(agent, LlmAgent):
            found.append(agent)
            for tool in agent.tools:
                if isinstance(tool, AgentTool):
                    walk(tool.agent)

        for sub_agent in agent.sub_agents:
            walk(sub_agent)

    walk(root_agent)
    return found


class DefaultModelTest(unittest.TestCase):
    def _models_for_env(self, model_override):
        env = {
            "GOOGLE_API_KEY": "test-google-key",
            "FIRECRAWL_API_KEY": "test-firecrawl-key",
        }
        if model_override is not None:
            env["GEMINI_MODEL"] = model_override

        module_name = f"ai_seo_audit_team_agent_{model_override or 'default'}"
        with patch.dict(os.environ, env, clear=True):
            module = _load_agent_module(module_name)

        agents = _llm_agents(module.root_agent)
        self.assertEqual(4, len(agents), [agent.name for agent in agents])
        return {agent.name: agent.model for agent in agents}

    def test_firecrawl_stdio_configuration(self):
        with patch.dict(os.environ, {"FIRECRAWL_API_KEY": "test-firecrawl-key"}, clear=True):
            module = _load_agent_module("seo_firecrawl_test")
        server = module.firecrawl_toolset.connection_params.server_params
        self.assertEqual(server.command, "npx")
        self.assertIn("firecrawl-mcp", server.args)
        self.assertEqual(server.env["FIRECRAWL_API_KEY"], "test-firecrawl-key")

    def test_default_model_reaches_every_llm_agent(self):
        models = self._models_for_env(None)
        self.assertEqual({DEFAULT_MODEL}, set(models.values()), models)

    def test_model_override_reaches_every_llm_agent(self):
        override = "gemini-test-override"
        models = self._models_for_env(override)
        self.assertEqual({override}, set(models.values()), models)

    def test_readme_documents_current_default_and_override(self):
        readme = APP_DIR / "README.md"
        self.assertTrue(readme.is_file())
        contents = readme.read_text(encoding="utf-8")
        self.assertNotIn("Gemini 2.5 Flash", contents)
        self.assertNotIn("gemini-2.5-flash", contents)
        self.assertIn("GEMINI_MODEL", contents)
        self.assertIn(DEFAULT_MODEL, contents)


if __name__ == "__main__":
    unittest.main()
