"""Offline tests: no Claude Code CLI, no network. The analyst session is replaced by a fake that writes files.

  python -m unittest discover -s tests -v      (or: pytest tests -v)
"""
import csv, io, json, os, shutil, sys, tempfile, textwrap, unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
sys.path.insert(0, APP)
import many_analysts as M  # noqa: E402
import fetch_data as F  # noqa: E402

STUDY = {"title": "t", "data": "data/penguins.csv", "data_note": "n", "question": "q?", "estimand": "e",
         "verdict_rule": "v", "scale": {"min": -1, "max": 1, "log": False, "null": 0}}


def fake_claude(script_effect, claimed_effect=None):
    """A stand-in analyst: writes analysis.py (which writes result.json) and a claimed result.json."""
    def run(prompt, cwd, model, timeout, budget=None):
        assert "data/penguins.csv" in prompt and os.path.exists(os.path.join(cwd, "data", "penguins.csv"))
        res = {"verdict": "positive", "effect": script_effect, "ci95": None, "n_used": 1,
               "adjusted_for": ["species"], "stratified_by": [], "excluded": "", "method": "m", "conclusion": "c"}
        with open(os.path.join(cwd, "analysis.py"), "w") as f:
            f.write(f"import json\njson.dump({res!r}, open('result.json', 'w'))\n")
        claimed = dict(res, effect=script_effect if claimed_effect is None else claimed_effect)
        json.dump(claimed, open(os.path.join(cwd, "result.json"), "w"))
        return {"result": "c", "total_cost_usd": 0.01, "wall_s": 0.0, "modelUsage": {model: {}}}
    return run


def rec(framing, verdict, effect, used):
    return {"id": framing, "framing": framing, "model": "m", "reproduced": True, "rerun_status": "ran",
            "claimed": {"verdict": verdict, "effect": effect, "adjusted_for": used, "stratified_by": []}}


class RunAnalyst(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_reproduced_when_script_matches_claim(self):
        with mock.patch.object(M, "claude", fake_claude(0.5)):
            r = M.run_analyst(STUDY, "neutral", "sonnet", self.tmp, 60)
        self.assertTrue(r["reproduced"])
        self.assertEqual(r["rerun_status"], "ran")
        # the study's data copy is removed; only what the analyst wrote stays
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "neutral__sonnet", "work", "data", "penguins.csv")))

    def test_not_reproduced_when_claim_differs_from_script(self):
        with mock.patch.object(M, "claude", fake_claude(0.5, claimed_effect=0.9)):
            r = M.run_analyst(STUDY, "skeptic", "sonnet", self.tmp, 60)
        self.assertIs(r["reproduced"], False)

    def test_cached_record_is_reused(self):
        with mock.patch.object(M, "claude", fake_claude(0.5)):
            M.run_analyst(STUDY, "neutral", "sonnet", self.tmp, 60)
        with mock.patch.object(M, "claude", side_effect=AssertionError("should not run")):
            self.assertTrue(M.run_analyst(STUDY, "neutral", "sonnet", self.tmp, 60)["reproduced"])

    def test_rerun_without_script(self):
        self.assertEqual(M.rerun(self.tmp), ("no-script", None))


class Summary(unittest.TestCase):
    def test_splitter_and_mover(self):
        recs = [rec("a", "positive", 0.6, ["species"]), rec("b", "positive", 0.7, ["species", "sex"]),
                rec("c", "negative", -0.4, []), {"id": "d", "framing": "x", "claimed": None, "reproduced": None}]
        s = M.summarize(STUDY, recs)
        self.assertEqual((s["analysts"], s["handed_in"]), (4, 3))
        self.assertEqual(s["splitter"], {"column": "species", "with": "positive", "without": "negative"})
        self.assertEqual(s["mover"]["column"], "species")
        self.assertEqual(s["verdicts"], {"positive": 2, "negative": 1})

    def test_effect_of_rejects_non_numbers(self):
        self.assertIsNone(M.effect_of({"effect": "1.2"}))
        self.assertIsNone(M.effect_of({"effect": float("nan")}))
        self.assertEqual(M.effect_of({"standardized_effect": 2}), 2.0)

    def test_report_writes_na_for_missing(self):
        tmp = tempfile.mkdtemp()
        try:
            recs = [rec("a", "positive", 0.6, ["species"]),
                    {"id": "d", "framing": "x", "claimed": None, "reproduced": None, "rerun_status": "no-script"}]
            M.report(STUDY, recs, M.summarize(STUDY, recs), tmp)
            page = open(os.path.join(tmp, "report.html"), encoding="utf-8").read()
            self.assertIn("N/A", page)
            self.assertIn("no-script", page)
            self.assertEqual(len(json.load(open(os.path.join(tmp, "report.json")))["analysts"]), 2)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_reference_results_load(self):
        study = json.load(open(os.path.join(APP, "studies", "redcards.json")))
        ref = M.reference(study)
        self.assertEqual(len(ref), 29)
        self.assertAlmostEqual(min(x["effect"] for x in ref), 0.89, places=2)


class Safety(unittest.TestCase):
    def test_confirm_defaults_to_no(self):
        self.assertFalse(M.confirm(2, "out", False, ask=lambda _: ""))
        self.assertFalse(M.confirm(2, "out", False, ask=mock.Mock(side_effect=EOFError)))
        self.assertTrue(M.confirm(2, "out", False, ask=lambda _: "y"))
        self.assertTrue(M.confirm(2, "out", True, ask=mock.Mock(side_effect=AssertionError)))

    def test_budget_reaches_the_cli(self):
        with mock.patch.object(M.subprocess, "run") as run:
            run.return_value = mock.Mock(stdout='{"result": "x"}', stderr="")
            M.claude("p", ".", "sonnet", 5, budget=0.5)
        cmd = run.call_args[0][0]
        self.assertEqual(cmd[cmd.index("--max-budget-usd") + 1], "0.5")
        self.assertIn("--strict-mcp-config", cmd)
        self.assertEqual(run.call_args[1]["env"]["CLAUDE_CODE_DISABLE_CLAUDE_MDS"], "1")


class FetchData(unittest.TestCase):
    def test_strip_names_drops_name_and_photo(self):
        src = io.StringIO("playerShort,player,photoID,redCards\nab,Alice B,1.jpg,0\ncd,Carl D,2.jpg,1\n")
        dst = io.StringIO()
        n, cols = F.strip_names(src, dst)
        self.assertEqual((n, cols), (2, ["playerShort", "redCards"]))
        self.assertEqual(list(csv.reader(io.StringIO(dst.getvalue()))), [["playerShort", "redCards"], ["ab", "0"], ["cd", "1"]])
        self.assertNotIn("Alice", dst.getvalue())


if __name__ == "__main__":
    unittest.main()
