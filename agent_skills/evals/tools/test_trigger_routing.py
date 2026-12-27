"""Run the routing check against a two-skill catalog."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import run_trigger_evals as runner


class TriggerRoutingTest(unittest.TestCase):
    def check_prompt(self, target, prompt):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, words in (("alpha", "review draft chapter"), ("beta", "review patch branch")):
                (root / name).mkdir()
                (root / name / "SKILL.md").write_text(
                    f"---\nname: {name}\ndescription: {words}\n---\n", encoding="utf-8"
                )
                cases = [
                    {"id": "positive", "prompt": prompt if name == target else words, "should_trigger": True},
                    {"id": "negative", "prompt": "paint mural", "should_trigger": False},
                ]
                dest = root / "evals" / name
                dest.mkdir(parents=True)
                (dest / "trigger-cases.json").write_text(json.dumps({"cases": cases}), encoding="utf-8")
            out = io.StringIO()
            with patch.multiple(runner, SKILLS_ROOT=root, EVALS_ROOT=root / "evals"), redirect_stdout(out):
                return runner.main(), out.getvalue()

    def test_equal_scores_fail_for_either_target(self):
        for target in ("alpha", "beta"):
            with self.subTest(target=target):
                code, output = self.check_prompt(target, "review")
                self.assertEqual(code, 1, output)
                self.assertIn("ties", output)

    def test_unique_winner(self):
        self.assertEqual(self.check_prompt("alpha", "review draft")[0], 0)
        self.assertEqual(self.check_prompt("alpha", "review patch")[0], 1)


if __name__ == "__main__":
    unittest.main()
