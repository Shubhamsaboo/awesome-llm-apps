"""Exercise the registered capacity tool through the offline investigation UI."""

import json
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from streamlit.testing.v1 import AppTest


APP = Path(__file__).with_name("fraud_investigation_agent.py")


class CapacityCalculationTests(unittest.TestCase):
    def setUp(self):
        self.arguments = {}
        self.result = None

        def create_agent(**kwargs):
            tools = {tool.__name__: tool for tool in kwargs["tools"]}

            def run(query, stream):
                raw = tools["calculate_max_capacity"](**self.arguments)
                self.result = json.loads(raw)
                return iter([SimpleNamespace(content=raw)])

            return SimpleNamespace(run=run)

        agent_module = ModuleType("agno.agent")
        agent_module.Agent = create_agent
        model_module = ModuleType("agno.models.openrouter")
        model_module.OpenRouter = Mock()
        imports = patch.dict(sys.modules, {
            "agno.agent": agent_module,
            "agno.models.openrouter": model_module,
        })
        imports.start()
        self.addCleanup(imports.stop)
        requests = patch("requests.get", side_effect=AssertionError("Unexpected network request"))
        requests.start()
        self.addCleanup(requests.stop)

    def calculate(self, area, ratio=0.65):
        self.arguments = {"building_sqft": area, "usable_ratio": ratio}
        self.result = None
        app = AppTest.from_file(str(APP)).run()
        self.assertEqual(len(app.exception), 0)
        app.text_input[0].input("offline-key").run()
        app.button[0].click().run()
        self.assertEqual(len(app.exception), 0)
        self.assertIsNotNone(self.result, [error.value for error in app.error])
        return self.result

    def test_decimal_boundary_does_not_drop_a_whole_place(self):
        result = self.calculate(350, 0.7)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["max_legal_capacity"], 7)
        self.assertEqual(result["usable_sqft"], 245)

    def test_invalid_numeric_inputs_return_structured_errors(self):
        for area, ratio in [
            (350, -0.1), (350, 1.01), (350, 65),
            (350, float("nan")), (350, float("inf")),
            (float("nan"), 0.65), (float("inf"), 0.65),
        ]:
            with self.subTest(area=area, ratio=ratio):
                result = self.calculate(area, ratio)
                self.assertEqual(result["status"], "error")
                self.assertNotIn("max_legal_capacity", result)

    def test_valid_inputs_keep_flooring_and_existing_thresholds(self):
        for area, ratio, expected in [
            (7000, 0.65, 130),
            (350, 0.6999999999999999, 6),
            (100, 0.25, 0),
            (350, 0, 0),
            (350, 1, 10),
        ]:
            with self.subTest(area=area, ratio=ratio):
                result = self.calculate(area, ratio)
                self.assertEqual(result["status"], "ok")
                self.assertEqual(result["max_legal_capacity"], expected)
                self.assertEqual(result["sqft_per_child_required"], 35)
                self.assertEqual(result["regulation"], "IL DCFS Title 89, Part 407")


if __name__ == "__main__":
    unittest.main()
