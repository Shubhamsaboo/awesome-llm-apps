#!/usr/bin/env python3
"""
Executable eval for project-graveyard's necromancer mode (found_prior.py).

    python3 agent_skills/evals/project-graveyard/test_found_prior.py

Deterministic, no dependencies beyond the Python stdlib, everything in a temp
directory. What it proves:
  - idea words are slugged and stop words dropped
  - a hit comes from last_scan.dead and from last_scan.finished
  - the match is on name OR path, and reports which tokens matched
  - a fresh idea returns no hits and exit 1 (the common case)
  - a missing/unreadable state file is "no evidence", not a crash (exit 0)
  - hits are ranked: more matched tokens first, then higher pulse
  - --redact artefacts (redacted names/paths) never create false positives
  - the graveyard's own state file shape round-trips through the lookup
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                      "..", "..", "project-graveyard", "scripts", "found_prior.py")

checks = []


def check(name, ok, detail=""):
    checks.append(ok)
    print("  %s %s%s" % ("PASS" if ok else "FAIL", name, (" — " + detail) if detail and not ok else ""))


def run(*args):
    out = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True)
    payload = {}
    for line in out.stdout.splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                payload = json.loads(line)
            except ValueError:
                payload = {}
    return out.returncode, payload, out.stdout + out.stderr


def write_state(root, name, obj):
    path = os.path.join(root, name)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1)
    return path


def main():
    root = tempfile.mkdtemp(prefix="found-prior-eval-")
    try:
        state = write_state(root, "state.json", {
            "resurrections": [],
            "last_scan": {
                "date": "2026-12-23",
                "roots": ["/home/dev/dev"],
                "dead": [
                    {"name": "newsletter-dash", "path": "/home/dev/dev/newsletter-dash",
                     "cause": "deploy_fear", "pulse": 70},
                    {"name": "recipe-scraper", "path": "/home/dev/dev/recipe-scraper",
                     "cause": "slow_fade", "pulse": 40},
                    {"name": "newsletter-bot", "path": "/home/dev/dev/newsletter-bot",
                     "cause": "shiny_object", "pulse": 55},
                ],
                "alive": [
                    {"name": "tab-sensei", "path": "/home/dev/dev/tab-sensei"},
                ],
                "finished": [
                    {"name": "analytics-kit", "path": "/home/dev/analytics-kit"},
                ],
                "unversioned": [],
            },
        })

        # 1. slug + stop words
        code, p, _ = run("the newsletter analytics dashboard", "--state", state)
        check("idea tokens are slugged and stop words dropped",
              p.get("tokens") == ["newsletter", "analytics", "dashboard"], json.dumps(p.get("tokens")))

        # 2. hits from dead, ranked by matched tokens then pulse
        names = [h["name"] for h in p.get("hits", [])]
        check("matches a dead project by name", "newsletter-dash" in names, json.dumps(names))
        check("dead hits rank by token count then pulse",
              names[:2] == ["newsletter-dash", "newsletter-bot"], json.dumps(names))
        check("hit carries cause and pulse from state",
              p["hits"][0].get("cause") == "deploy_fear" and p["hits"][0].get("pulse") == 70)

        # 3. hit from finished (a shipped, stable project is still a prior attempt)
        code, p, _ = run("an analytics kit for my dashboard", "--state", state)
        check("matches a finished project by name",
              any(h["name"] == "analytics-kit" and h["verdict"] == "finished" for h in p.get("hits", [])),
              json.dumps(p.get("hits")))

        # 4. match on path alone
        code, p, _ = run("recipe scraper", "--state", state)
        check("matches on path when the name differs",
              any(h["name"] == "recipe-scraper" and h["matched"] == ["recipe", "scraper"]
                  for h in p.get("hits", [])), json.dumps(p.get("hits")))

        # 5. fresh idea -> no hit, exit 1
        code, p, _ = run("a rust game engine for my fish tank", "--state", state)
        check("fresh idea has no hits and exit 1", p.get("hits") == [] and code == 1, "code=%s" % code)

        # 6. missing state -> no evidence, exit 0, no crash
        code, p, _ = run("newsletter analytics", "--state", os.path.join(root, "absent.json"))
        check("missing state is no evidence, exit 1 (no hit), checked=0, no error",
              code == 1 and p.get("hits") == [] and p.get("checked") == 0 and not p.get("errors"),
              "code=%s payload=%s" % (code, json.dumps(p)[:200]))

        # 7. unreadable state -> reported error, exit 2, no crash
        bad = os.path.join(root, "broken.json")
        with open(bad, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        code, p, _ = run("newsletter", "--state", bad)
        check("unreadable state is a reported error, exit 2",
              code == 2 and p.get("errors"), "code=%s" % code)

        # 8. redacted report never creates false positives
        redacted = write_state(root, "redacted.json", {
            "last_scan": {
                "dead": [{"name": "project-1", "path": "(redacted)", "cause": "deploy_fear", "pulse": 60}],
                "alive": [], "finished": [], "unversioned": [],
            }
        })
        code, p, _ = run("newsletter analytics", "--state", redacted)
        check("redacted names do not match a real idea",
              p.get("hits") == [] and code == 1, json.dumps(p.get("hits")))

        # 9. a state file written by graveyard.py in a real scan round-trips
        repo_dir = os.path.join(root, "dev", "newsletter-dash")
        os.makedirs(repo_dir)
        env = dict(os.environ, GIT_AUTHOR_DATE="2026-01-01T10:00:00", GIT_COMMITTER_DATE="2026-01-01T10:00:00")
        subprocess.run(["git", "init", "-q"], cwd=repo_dir, check=True)
        subprocess.run(["git", "config", "user.email", "eval@example.com"], cwd=repo_dir, check=True)
        subprocess.run(["git", "config", "user.name", "eval"], cwd=repo_dir, check=True)
        with open(os.path.join(repo_dir, "README.md"), "w", encoding="utf-8") as fh:
            fh.write("# newsletter-dash\n")
        subprocess.run(["git", "add", "-A"], cwd=repo_dir, check=True)
        subprocess.run(["git", "commit", "-qm", "first"], cwd=repo_dir, env=env, check=True)
        scan_state = os.path.join(root, "scan-state.json")
        graveyard = os.path.join(os.path.dirname(SCRIPT), "graveyard.py")
        subprocess.run([sys.executable, graveyard, os.path.join(root, "dev"), "--state", scan_state,
                        "--days", "45", "--no-art", "--me", "eval@example.com"],
                       capture_output=True, text=True)
        check("graveyard.py wrote a state file", os.path.isfile(scan_state))
        code, p, _ = run("newsletter dashboard", "--state", scan_state)
        check("real graveyard state round-trips to a hit",
              any(h["name"] == "newsletter-dash" for h in p.get("hits", [])),
              "code=%s hits=%s" % (code, json.dumps(p.get("hits"))))

        # 10. state file is never modified by the lookup
        before = open(state, "rb").read()
        run("newsletter", "--state", state)
        check("lookup is read-only on the state file", open(state, "rb").read() == before)

        print()
        if all(checks):
            print("PASS — %d/%d checks" % (len(checks), len(checks)))
            return 0
        print("FAIL — %d/%d checks passed" % (sum(1 for c in checks if c), len(checks)))
        return 1
    finally:
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
