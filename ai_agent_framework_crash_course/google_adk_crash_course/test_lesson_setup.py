"""Check the documented setup paths without running commands from the READMEs."""

import unittest
from pathlib import Path


COURSE = Path(__file__).resolve().parent
REPO = COURSE.parent.parent
LESSONS = {
    "3_structured_output_agent/3_1_customer_support_ticket_agent": "customer_support_agent",
    "3_structured_output_agent/3_2_email_agent": "email_generator_agent",
    "4_tool_using_agent/4_1_builtin_tools": ".",
    "4_tool_using_agent/4_2_function_tools": ".",
    "4_tool_using_agent/4_3_thirdparty_tools": ".",
    "4_tool_using_agent/4_4_mcp_tools": ".",
}


class LessonSetupTests(unittest.TestCase):
    def test_setup_from_repo_root(self):
        for path, env_dir in LESSONS.items():
            with self.subTest(lesson=path):
                lesson = COURSE / path
                lines = (lesson / "README.md").read_text(encoding="utf-8").splitlines()
                commands = []
                for line in lines:
                    words = line.split()
                    if words == ["adk", "web"]:
                        break
                    if words and (words[0] in ("cd", "cp") or words[:3] == ["pip", "install", "-r"]):
                        commands.append(" ".join(words))
                else:
                    self.fail("Missing adk web launch command")

                template = Path(env_dir) / ".env.example"
                destination = Path(env_dir) / ".env"
                self.assertEqual(commands[:1], [f"cd {lesson.relative_to(REPO).as_posix()}"])
                self.assertCountEqual(commands[1:], [
                    "pip install -r requirements.txt",
                    f"cp -i {template.as_posix()} {destination.as_posix()}",
                ])
                for required in (template, "requirements.txt"):
                    self.assertTrue((lesson / required).is_file(), f"Missing {required}")


if __name__ == "__main__":
    unittest.main()
