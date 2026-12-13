import importlib
import os
from pathlib import Path
import unittest


class DefaultModelTest(unittest.TestCase):
    def setUp(self):
        self.original_model = os.environ.pop("GEMINI_MODEL", None)
        os.environ.setdefault("GOOGLE_API_KEY", "test-api-key")

    def tearDown(self):
        if self.original_model is None:
            os.environ.pop("GEMINI_MODEL", None)
        else:
            os.environ["GEMINI_MODEL"] = self.original_model

    @staticmethod
    def reload_app():
        module_name = (
            f"{__package__}.ai_consultant_agent"
            if __package__
            else "ai_consultant_agent"
        )
        app = importlib.import_module(module_name)
        return importlib.reload(app)

    def test_default_model(self):
        app = self.reload_app()
        self.assertEqual(app.MODEL_ID, "gemini-3.5-flash-lite")

    def test_model_env_override(self):
        os.environ["GEMINI_MODEL"] = "gemini-test-model"
        app = self.reload_app()
        self.assertEqual(app.MODEL_ID, "gemini-test-model")

    def test_root_agent_uses_selected_model(self):
        app = self.reload_app()
        self.assertEqual(app.root_agent.model, "gemini-3.5-flash-lite")

    def test_readme_names_current_model(self):
        readme_path = Path(__file__).with_name("README.md")
        self.assertTrue(readme_path.is_file())
        readme = readme_path.read_text(encoding="utf-8")
        self.assertNotIn("gemini-2.5-flash", readme)
        self.assertNotIn("Gemini 2.5 Flash", readme)


if __name__ == "__main__":
    unittest.main()
