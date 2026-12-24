import ast
import unittest
from pathlib import Path


SOURCE = Path(__file__).with_name("music_generator_agent.py")
TREE = ast.parse(SOURCE.read_text(encoding="utf-8"))
CONSTANTS = [node.value for node in ast.walk(TREE) if isinstance(node, ast.Constant)]


class ModelConfigTest(unittest.TestCase):
    def test_no_retired_model_constant(self):
        self.assertNotIn("gpt-" + "4o", CONSTANTS)

    def test_default_model_is_present(self):
        self.assertIn("OPENAI_MODEL", CONSTANTS)
        self.assertIn("gpt-6-luna", CONSTANTS)

    def test_openai_chat_uses_model_setting(self):
        uses_model = any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "OpenAIChat"
            and any(
                keyword.arg == "id"
                and isinstance(keyword.value, ast.Name)
                and keyword.value.id == "MODEL"
                for keyword in node.keywords
            )
            for node in ast.walk(TREE)
        )
        self.assertTrue(uses_model)


if __name__ == "__main__":
    unittest.main()
