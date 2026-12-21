import ast
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
APP_FILE = APP_DIR / "ai_real_estate_agent_team.py"
README_FILE = APP_DIR / "README.md"


class TestDefaultGeminiModel(unittest.TestCase):
    def test_no_retired_gemini_25_flash_in_source_or_readme(self):
        self.assertNotIn("gemini-2.5-flash", APP_FILE.read_text(encoding="utf-8"))
        self.assertNotIn("gemini-2.5-flash", README_FILE.read_text(encoding="utf-8"))

    def test_default_model_constant_and_env_override_in_ast(self):
        tree = ast.parse(APP_FILE.read_text(encoding="utf-8"), filename=str(APP_FILE))
        found_default = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "DEFAULT_GEMINI_MODEL":
                        src_seg = ast.unparse(node.value)
                        self.assertIn("GEMINI_MODEL_ID", src_seg)
                        self.assertIn("gemini-3.5-flash-lite", src_seg)
                        found_default = True
        self.assertTrue(found_default, "DEFAULT_GEMINI_MODEL assignment not found")

    def test_sequential_analysis_uses_single_model_id_for_all_agents(self):
        source = APP_FILE.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(APP_FILE))
        func = next(
            node
            for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "run_sequential_analysis"
        )
        fn_src = ast.unparse(func)
        self.assertIn("os.getenv('GEMINI_MODEL_ID', DEFAULT_GEMINI_MODEL)", fn_src)
        self.assertIn("Gemini(id=model_id", fn_src)
        self.assertIn("model_id=model_id", fn_src)


if __name__ == "__main__":
    unittest.main()
