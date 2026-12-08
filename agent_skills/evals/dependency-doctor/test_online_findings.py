"""Exercise the online CLI with deterministic PyPI JSON responses."""

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "dependency-doctor" / "scripts"))
import dep_doctor


class OnlineFindingsTests(unittest.TestCase):
    def run_doctor(self, files):
        payload = json.dumps({"releases": {"1.0": files}}).encode()
        with tempfile.TemporaryDirectory() as temp_dir:
            manifest = Path(temp_dir) / "requirements.txt"
            manifest.write_text("example-package==1.0\n", encoding="utf-8")
            output = io.StringIO()
            with patch("urllib.request.urlopen", return_value=io.BytesIO(payload)), contextlib.redirect_stdout(output):
                self.assertEqual(dep_doctor.main([str(manifest), "--json", "--online"]), 0)
            return json.loads(output.getvalue())

    def test_null_yank_reason_still_reports_yanked_release(self):
        report = self.run_doctor([{"yanked": True, "yanked_reason": None}])
        self.assertEqual(report["summary"]["by_kind"], {"yanked-release": 1})
        self.assertEqual(report["findings"][0]["severity"], "high")
        self.assertNotIn("PyPI reason:", report["findings"][0]["why"])

    def test_mixed_optional_reasons_keep_nonempty_unique_reasons(self):
        report = self.run_doctor([
            {"yanked": True, "yanked_reason": None},
            {"yanked": True, "yanked_reason": "  Broken wheel  "},
            {"yanked": True, "yanked_reason": "Broken wheel"},
            {"yanked": True},
        ])
        self.assertEqual(report["findings"][0]["why"].count("Broken wheel"), 1)
        self.assertTrue(report["summary"]["online"])

    def test_missing_or_blank_reasons_remain_supported(self):
        for extra in ({}, {"yanked_reason": ""}, {"yanked_reason": "   "}):
            with self.subTest(extra=extra):
                report = self.run_doctor([{"yanked": True, **extra}])
                self.assertEqual(report["summary"]["by_kind"], {"yanked-release": 1})

    def test_release_with_an_available_distribution_is_not_fully_yanked(self):
        report = self.run_doctor([
            {"yanked": True, "yanked_reason": None},
            {"yanked": False, "yanked_reason": None},
        ])
        self.assertEqual(report["findings"], [])


if __name__ == "__main__":
    unittest.main()
