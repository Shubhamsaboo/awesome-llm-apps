import importlib
import os
import unittest
from pathlib import Path
from unittest.mock import patch

DEFAULT_MODEL = "gemini-3.5-flash-lite"
OVERRIDE_MODEL = "gemini-test-override"


class DefaultModelTest(unittest.TestCase):
    @staticmethod
    def build_agents(model_override=None):
        environment = {"GOOGLE_API_KEY": "test-api-key"}
        if model_override is not None:
            environment["GEMINI_MODEL"] = model_override

        module_name = (
            f"{__package__}.ai_financial_coach_agent"
            if __package__
            else "ai_financial_coach_agent"
        )
        with (
            patch.dict(os.environ, environment, clear=True),
            patch("dotenv.load_dotenv", return_value=False),
        ):
            app = importlib.import_module(module_name)
            app = importlib.reload(app)
            system = app.FinanceAdvisorSystem()

        agents = list(system.coordinator_agent.sub_agents)
        return agents

    def assert_all_agents_use(self, expected_model, model_override=None):
        agents = self.build_agents(model_override)
        self.assertEqual(len(agents), 3)
        self.assertEqual([agent.model for agent in agents], [expected_model] * 3)

    def test_default_model_reaches_all_agents(self):
        self.assert_all_agents_use(DEFAULT_MODEL)

    def test_model_override_reaches_all_agents(self):
        self.assert_all_agents_use(OVERRIDE_MODEL, OVERRIDE_MODEL)

    def test_readme_documents_model_configuration(self):
        readme_path = Path(__file__).with_name("README.md")
        self.assertTrue(readme_path.is_file())
        readme = readme_path.read_text(encoding="utf-8")
        self.assertIn("GEMINI_MODEL", readme)
        self.assertIn(DEFAULT_MODEL, readme)


if __name__ == "__main__":
    unittest.main()
