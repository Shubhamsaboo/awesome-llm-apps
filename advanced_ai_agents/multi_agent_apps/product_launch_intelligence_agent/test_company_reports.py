"""Offline Streamlit regressions for company-scoped analysis results."""

import os
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from streamlit.testing.v1 import AppTest


APP = Path(__file__).with_name("product_launch_intelligence_agent.py")
REPORTS = ("competitor", "sentiment", "metrics")


class CompanyReportTests(unittest.TestCase):
    def setUp(self):
        self.company = "Alpha Company"
        self.run_team = Mock(side_effect=lambda prompt: SimpleNamespace(
            content=f"Report for {self.company}"
        ))
        attributes = {
            "agno.agent": {"Agent": Mock()},
            "agno.run.agent": {"RunOutput": object},
            "agno.team": {"Team": Mock(return_value=SimpleNamespace(run=self.run_team))},
            "agno.models.openai": {"OpenAIResponses": Mock()},
            "agno.tools.firecrawl": {"FirecrawlTools": Mock()},
        }
        modules = {}
        for name, values in attributes.items():
            module = ModuleType(name)
            module.__dict__.update(values)
            modules[name] = module
        imports = patch.dict(sys.modules, modules)
        imports.start()
        self.addCleanup(imports.stop)
        environment = patch.dict(os.environ, clear=True)
        environment.start()
        self.addCleanup(environment.stop)
        dotenv = patch("dotenv.load_dotenv", return_value=False)
        dotenv.start()
        self.addCleanup(dotenv.stop)

    def company_input(self, app):
        return next(widget for widget in app.text_input if widget.label == "Company Name")

    def test_market_context_is_cleared_on_company_change(self):
        module = ModuleType("market_context")
        module.market_context = Mock(return_value="Alpha news")
        with patch.dict(sys.modules, {"market_context": module}):
            app = AppTest.from_file(str(APP)).run()
            self.company_input(app).input(self.company)
            next(w for w in app.text_input if w.label == "Google API Key").input("offline-key").run()
            app.button(key="market_btn").click().run()
            self.assertEqual(app.session_state["market_response"], "Alpha news")
            self.company_input(app).input("Beta Company").run()
            self.assert_reports_empty(app)
            module.market_context.assert_called_once_with(self.company, "offline-key")

    def app_with_reports(self):
        app = AppTest.from_file(str(APP)).run()
        for widget in app.text_input:
            if widget.label.endswith("API Key"):
                widget.input("offline-key")
        self.company_input(app).input(self.company).run()
        for report in REPORTS:
            app.button(key=f"{report}_btn").click().run()
            self.assertEqual(len(app.exception), 0)
        self.assertEqual(self.run_team.call_count, 6)
        return app

    def assert_reports_empty(self, app):
        self.assertEqual(len(app.exception), 0)
        for report in REPORTS:
            self.assertIsNone(app.session_state[f"{report}_response"])
        self.assertIsNone(app.session_state["market_response"])
        self.assertFalse(any("Report for Alpha Company" in x.value for x in app.markdown))

    def test_changing_company_clears_all_reports_before_the_next_request(self):
        app = self.app_with_reports()
        self.company = "Beta Company"
        self.company_input(app).input(self.company).run()
        self.assert_reports_empty(app)
        self.assertEqual(self.run_team.call_count, 6)
        app.button(key="competitor_btn").click().run()
        self.assertEqual(app.session_state.competitor_response, "Report for Beta Company")
        self.assertIsNone(app.session_state.sentiment_response)
        self.assertIsNone(app.session_state.metrics_response)
        self.assertIn("Beta Company", self.run_team.call_args.args[0])

    def test_clearing_then_reentering_a_company_does_not_revive_old_reports(self):
        app = self.app_with_reports()
        self.company_input(app).input("").run()
        self.company_input(app).input(self.company).run()
        self.assert_reports_empty(app)
        self.assertEqual(self.run_team.call_count, 6)

    def test_rerunning_the_same_company_preserves_reports(self):
        app = self.app_with_reports()
        app.run()
        for report in REPORTS:
            self.assertEqual(app.session_state[f"{report}_response"], "Report for Alpha Company")
        self.assertEqual(self.run_team.call_count, 6)


if __name__ == "__main__":
    unittest.main()
