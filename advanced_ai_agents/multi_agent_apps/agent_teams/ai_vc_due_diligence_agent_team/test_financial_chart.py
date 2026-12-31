"""Offline checks of the registered chart tool with real Matplotlib rendering."""

import asyncio
from datetime import datetime
import importlib
from pathlib import Path
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


APP = Path(__file__).resolve().parent


class FinancialChartTests(unittest.TestCase):
    def setUp(self):
        # Keep ADK model execution and artifact storage offline. Import the
        # actual agent package so the test calls its registered chart tool.
        modules = {name: ModuleType(name) for name in (
            "google", "google.adk", "google.adk.agents", "google.adk.tools",
            "google.adk.code_executors", "google.genai",
        )}
        modules["google.adk.agents"].LlmAgent = SimpleNamespace
        modules["google.adk.agents"].SequentialAgent = SimpleNamespace
        modules["google.adk.tools"].ToolContext = object
        modules["google.adk.tools"].google_search = object()
        modules["google.adk.code_executors"].BuiltInCodeExecutor = SimpleNamespace
        modules["google.genai"].Client = SimpleNamespace
        modules["google.genai"].types = SimpleNamespace(Part=SimpleNamespace(
            from_bytes=lambda **kwargs: SimpleNamespace(inline_data=SimpleNamespace(**kwargs))
        ))
        imports = patch.dict(sys.modules, modules)
        imports.start()
        self.addCleanup(imports.stop)
        paths = patch.object(sys, "path", [str(APP.parent), *sys.path])
        paths.start()
        self.addCleanup(paths.stop)
        package = importlib.import_module(APP.name)
        self.tools = importlib.import_module(f"{APP.name}.tools")
        financial_agent = next(
            agent for agent in package.root_agent.sub_agents[0].sub_agents
            if agent.name == "FinancialModelingAgent"
        )
        self.chart = financial_agent.tools[0]
        self.assertIs(self.chart, self.tools.generate_financial_chart)

        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.tools.OUTPUTS_DIR = Path(directory.name)
        self.context = SimpleNamespace(save_artifact=AsyncMock(return_value=2))
        self.figures_before = set(plt.get_fignums())
        self.addCleanup(self.close_new_figures)

    def close_new_figures(self):
        for number in set(plt.get_fignums()) - self.figures_before:
            plt.close(number)

    def render(self, year=2032, **overrides):
        arguments = dict(
            company_name="Example", current_arr=2,
            bear_rates="1,1,1,1,1", base_rates="2,2,2,2,2",
            bull_rates="3,3,3,3,3", tool_context=self.context,
        )
        arguments.update(overrides)
        with patch.object(self.tools, "datetime") as clock:
            clock.now.return_value = datetime(year, 6, 15)
            return asyncio.run(self.chart(**arguments))

    def assert_projection(self, year):
        figures = []
        subplots = plt.subplots

        def capture(*args, **kwargs):
            figure, axes = subplots(*args, **kwargs)
            figures.append((figure, axes))
            return figure, axes

        with patch.object(plt, "subplots", side_effect=capture):
            result = self.render(year=year)
        self.assertEqual(result["status"], "success")
        axes = figures[0][1]
        for line in axes.lines:
            self.assertEqual(line.get_xdata().tolist(), list(range(year, year + 6)))
        self.assertEqual(axes.lines[1].get_ydata().tolist(), [2, 4, 8, 16, 32, 64])
        self.assertEqual(result["summary"]["year_5_base"], "$64.0M")
        self.context.save_artifact.assert_awaited_once()
        payload = self.context.save_artifact.call_args.kwargs["artifact"].inline_data
        self.assertEqual(payload.mime_type, "image/png")
        self.assertTrue(payload.data.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual((self.tools.OUTPUTS_DIR / result["artifact"]).read_bytes(), payload.data)
        self.assertEqual(set(plt.get_fignums()), self.figures_before)

    def test_current_arr_starts_at_the_current_year(self):
        self.assert_projection(2032)

    def test_original_year_keeps_projection_values_and_png_output(self):
        self.assert_projection(2025)

    def test_other_horizons_are_not_reported_as_year_five(self):
        for years in (4, 6):
            with self.subTest(years=years):
                rates = ",".join(["2"] * years)
                result = self.render(bear_rates=rates, base_rates=rates, bull_rates=rates)
                self.assertEqual(result["status"], "error")
                self.assertIn("five", result["message"])
                self.assertNotIn("summary", result)
                self.context.save_artifact.assert_not_awaited()
                self.assertFalse(list(self.tools.OUTPUTS_DIR.glob("*.png")))
                self.assertEqual(set(plt.get_fignums()), self.figures_before)

    def test_mismatched_rate_lengths_do_not_leave_a_figure_open(self):
        result = self.render(bear_rates="1,1")
        self.assertEqual(result["status"], "error")
        self.context.save_artifact.assert_not_awaited()
        self.assertEqual(set(plt.get_fignums()), self.figures_before)

    def test_png_encoding_failure_does_not_leave_a_figure_open(self):
        with patch.object(plt, "savefig", side_effect=OSError("PNG encoding failed")):
            result = self.render()
        self.assertEqual(result["status"], "error")
        self.context.save_artifact.assert_not_awaited()
        self.assertEqual(set(plt.get_fignums()), self.figures_before)


if __name__ == "__main__":
    unittest.main()
