#!/usr/bin/env python3
"""Deterministic tests for personal-security bundled scripts. No model, no
network, no private data — every case runs against the skill's own fixtures.

check-results.py --self-test exercises the full validation fixture suite
(malformed rows, duplicates, unknown assets, ordering, evidence refs, audit
status rules). check-skill.py verifies the shipped file layout. Run:
python3 agent_skills/evals/personal-security/test_personal_security.py
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.normpath(os.path.join(HERE, "..", "..", "personal-security"))
SCRIPTS = os.path.join(SKILL, "scripts")

CASES = []
case = lambda f: CASES.append(f) or f


def run(script, *args):
    return subprocess.run(
        [sys.executable, os.path.join(SCRIPTS, script), *args],
        capture_output=True, text=True, timeout=120,
    )


@case
def check_results_self_test_passes():
    r = run("check-results.py", "--self-test")
    assert r.returncode == 0, (r.stdout + r.stderr)[-2000:]


@case
def check_skill_structure_passes():
    r = run("check-skill.py")
    assert r.returncode == 0, (r.stdout + r.stderr)[-2000:]


@case
def check_results_rejects_missing_results_file():
    r = run("check-results.py", "--results", "/nonexistent/check-results.jsonl")
    assert r.returncode != 0


@case
def classify_reports_rules_table():
    r = run("classify.py", "--help")
    assert r.returncode == 0 and "classif" in (r.stdout + r.stderr).lower()


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    bad = 0
    for c in CASES:
        try:
            c()
            print("ok  ", c.__name__)
        except Exception as e:
            bad += 1
            print("FAIL", c.__name__, type(e).__name__, e)
    print(f"{len(CASES) - bad}/{len(CASES)} passed")
    sys.exit(1 if bad else 0)
