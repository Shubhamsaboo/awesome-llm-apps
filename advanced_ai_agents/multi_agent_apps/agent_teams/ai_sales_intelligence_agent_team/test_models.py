"""Offline regression tests for Sales Intelligence Agent Team model configuration."""

import asyncio
import importlib
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch


APP = Path(__file__).resolve().parent


def _load_modules():
    modules = {
        name: ModuleType(name)
        for name in (
            "google",
            "google.adk",
            "google.adk.agents",
            "google.adk.tools",
            "google.genai",
        )
    }
    modules["google.adk.agents"].LlmAgent = SimpleNamespace
    modules["google.adk.agents"].SequentialAgent = SimpleNamespace
    modules["google.adk.tools"].ToolContext = object
    modules["google.adk.tools"].google_search = object()
    modules["google.genai"].Client = SimpleNamespace
    modules["google.genai"].types = SimpleNamespace(
        Part=SimpleNamespace(
            from_bytes=lambda **kwargs: SimpleNamespace(inline_data=SimpleNamespace(**kwargs))
        ),
        GenerateContentConfig=lambda **kwargs: SimpleNamespace(**kwargs),
    )
    return modules


class SalesIntelligenceModelTests(unittest.TestCase):
    def setUp(self):
        self._env = patch.dict("os.environ", {}, clear=False)
        self._env.start()
        self.addCleanup(self._env.stop)
        for var in ("GEMINI_FLASH_MODEL", "GEMINI_PRO_MODEL", "GEMINI_IMAGE_MODEL"):
            import os
            os.environ.pop(var, None)

        self._imports = patch.dict(sys.modules, _load_modules())
        self._imports.start()
        self.addCleanup(self._imports.stop)
        for mod_name in list(sys.modules):
            if mod_name == APP.name or mod_name.startswith(f"{APP.name}."):
                sys.modules.pop(mod_name, None)

        self._paths = patch.object(sys, "path", [str(APP.parent), *sys.path])
        self._paths.start()
        self.addCleanup(self._paths.stop)

        self.agent_mod = importlib.import_module(f"{APP.name}.agent")
        self.tools_mod = importlib.import_module(f"{APP.name}.tools")

    def test_no_retired_models_in_source(self):
        for filename in ("agent.py", "tools.py", "README.md"):
            content = (APP / filename).read_text(encoding="utf-8")
            self.assertNotIn("gemini-3-pro-preview", content)
            self.assertNotIn("gemini-3-pro-image-preview", content)
            self.assertNotIn("gemini-2.0-flash-exp", content)

    def test_default_models_and_env_overrides(self):
        self.assertEqual(self.agent_mod.root_agent.model, "gemini-3.8-flash")
        sub_agents = {a.name: a.model for a in self.agent_mod.battle_card_pipeline.sub_agents}
        self.assertEqual(sub_agents["CompetitorResearchAgent"], "gemini-3.8-flash")
        self.assertEqual(sub_agents["ProductFeatureAgent"], "gemini-3.8-flash")
        self.assertEqual(sub_agents["PositioningAnalyzer"], "gemini-3.1-pro-preview")
        self.assertEqual(sub_agents["StrengthsWeaknessesAgent"], "gemini-3.1-pro-preview")
        self.assertEqual(sub_agents["ObjectionHandlerAgent"], "gemini-3.1-pro-preview")
        self.assertEqual(sub_agents["BattleCardGenerator"], "gemini-3.8-flash")
        self.assertEqual(sub_agents["ComparisonChartAgent"], "gemini-3.8-flash")

        with patch.dict(
            "os.environ",
            {
                "GEMINI_FLASH_MODEL": " custom-flash ",
                "GEMINI_PRO_MODEL": " custom-pro ",
                "GEMINI_IMAGE_MODEL": " custom-image ",
            },
        ):
            self.assertEqual(self.agent_mod.get_gemini_flash_model(), "custom-flash")
            self.assertEqual(self.agent_mod.get_gemini_pro_model(), "custom-pro")
            self.assertEqual(self.tools_mod.get_gemini_flash_model(), "custom-flash")
            self.assertEqual(self.tools_mod.get_gemini_image_model(), "custom-image")

    def test_tools_use_configured_models_and_close_clients(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            self.tools_mod.OUTPUTS_DIR = Path(tmpdir)
            context = SimpleNamespace(save_artifact=AsyncMock(return_value=1))

            html_resp = SimpleNamespace(text="<html><body>Battle Card</body></html>")
            img_part = SimpleNamespace(
                inline_data=SimpleNamespace(data=b"png-bytes", mime_type="image/png")
            )
            img_resp = SimpleNamespace(
                candidates=[SimpleNamespace(content=SimpleNamespace(parts=[img_part]))],
                text="",
            )

            seen_models = []

            async def fake_generate_content(**kwargs):
                seen_models.append(kwargs["model"])
                return html_resp if len(seen_models) == 1 else img_resp

            fake_client = SimpleNamespace(
                aio=SimpleNamespace(
                    models=SimpleNamespace(generate_content=AsyncMock(side_effect=fake_generate_content)),
                    aclose=AsyncMock(),
                ),
                close=Mock(),
            )

            with patch.object(self.tools_mod, "Client", return_value=fake_client):
                res_html = asyncio.run(self.tools_mod.generate_battle_card_html("intel", context))
                res_img = asyncio.run(
                    self.tools_mod.generate_comparison_chart("CompA", "OurProd", "data", context)
                )

            self.assertEqual(res_html["status"], "success")
            self.assertEqual(res_img["status"], "success")
            self.assertEqual(seen_models, ["gemini-3.8-flash", "gemini-3-pro-image"])
            self.assertEqual(fake_client.aio.aclose.await_count, 2)
            self.assertEqual(fake_client.close.call_count, 2)


if __name__ == "__main__":
    unittest.main()
