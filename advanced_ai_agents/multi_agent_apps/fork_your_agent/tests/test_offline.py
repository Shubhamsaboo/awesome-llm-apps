"""Offline checks. No root, Docker, network or API key needed."""

import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app  # noqa: E402
import fork  # noqa: E402
import gvisor  # noqa: E402
import scripted  # noqa: E402

FIRST = {"role": "user", "content": "Remember ticket 0123abcd. The tests fail."}
SAMPLE = json.loads(app.SAMPLE.read_text())


def link(name, target):
    member = tarfile.TarInfo(name)
    member.type, member.linkname = tarfile.SYMTYPE, target
    return gvisor.contained(member).linkname


class Scripted(unittest.TestCase):
    def test_parent_runs_tests_then_reports(self):
        self.assertEqual(scripted.decide([FIRST])[1], "run_command")
        output = {"role": "tool", "content": "FAIL: test_fair (x)\nFAILED (failures=1)"}
        self.assertEqual(
            scripted.decide([FIRST, output]), ("answer", "0123abcd FAIL test_fair")
        )

    def test_fork_edits_before_testing(self):
        turn = [FIRST, {"role": "user", "content": "Try the idea round-up. Then run"}]
        self.assertIn("-(-total_cents", scripted.decide(turn)[2]["CodeContent"])
        turn.append({"role": "tool", "content": "written"})
        self.assertEqual(scripted.decide(turn)[1], "run_command")
        turn.append({"role": "tool", "content": "Ran 3 tests\n\nOK\n"})
        self.assertEqual(scripted.decide(turn), ("answer", "0123abcd PASS"))

    def test_fork_without_history_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "original conversation"):
            scripted.decide([{"role": "user", "content": "Try the idea round-up."}])

    def test_missing_result_is_not_a_pass(self):
        with self.assertRaises(ValueError):
            scripted.verdict("command not found")

    def test_exactly_two_ideas_are_right(self):
        passing = []
        for name, body in scripted.IDEAS.items():
            with tempfile.TemporaryDirectory() as folder:
                shutil.copy(ROOT / "sandbox/project/test_split.py", folder)
                Path(folder, "split.py").write_text(scripted.HEADER + body)
                run = subprocess.run(
                    [sys.executable, "-B", "-m", "unittest", "-q"],
                    cwd=folder,
                    capture_output=True,
                    timeout=30,
                )
            if run.returncode == 0:
                passing.append(name)
        self.assertEqual(passing, ["running-total", "spread-cents"])


class Winner(unittest.TestCase):
    def test_tests_beat_a_short_wrong_answer(self):
        wrong = {"name": "a", "passed": False, "claim": "PASS", "code": "x"}
        right = {"name": "b", "passed": True, "claim": "PASS", "code": "x y z"}
        self.assertEqual(fork.pick_winner([wrong, right]), "b")
        self.assertIsNone(fork.pick_winner([wrong]))


class ImageLinks(unittest.TestCase):
    def test_links_stay_inside_the_folder(self):
        self.assertEqual(link("usr/lib64/ld.so", "/lib/ld.so"), "../../lib/ld.so")
        self.assertEqual(link("bin", "usr/bin"), "usr/bin")
        self.assertEqual(link("a/evil", "../../../etc/passwd"), "../etc/passwd")


class Recording(unittest.TestCase):
    def test_every_fork_woke_identical_then_diverged(self):
        branches = SAMPLE["branches"]
        self.assertEqual(len(branches), 8)
        self.assertEqual(len({b["random_at_wake"] for b in branches}), 1)
        self.assertEqual(len({b["random_after_naming"] for b in branches}), 8)

    def test_winner_and_events_match_the_results(self):
        self.assertEqual(fork.pick_winner(SAMPLE["branches"]), SAMPLE["winner"])
        for branch in SAMPLE["branches"]:
            steps = [e["step"] for e in SAMPLE["events"] if e["who"] == branch["name"]]
            result = "passed" if branch["passed"] else "failed"
            self.assertEqual(steps, ["waking", "awake", "editing", "testing", result])

    def test_viewer_serves_it(self):
        with app.serve(app.SAMPLE, 0) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            url = f"http://127.0.0.1:{server.server_port}/"
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(url + "run.json", timeout=5) as response:
                self.assertEqual(json.load(response), SAMPLE)
            with opener.open(url, timeout=5) as response:
                self.assertIn(b"Fork Your Agent", response.read())
            server.shutdown()


if __name__ == "__main__":
    unittest.main()
