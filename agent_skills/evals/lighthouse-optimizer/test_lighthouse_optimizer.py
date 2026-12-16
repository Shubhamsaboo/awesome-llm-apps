#!/usr/bin/env python3
"""Deterministic offline eval for the lighthouse-optimizer skill.

Creates synthetic Lighthouse and PageSpeed Insights JSON fixtures in a temporary
directory, runs scripts/audit.mjs (zero external dependencies, no network/browser),
and verifies summary metrics, multi-run comparisons, and URL redaction.

    python3 agent_skills/evals/lighthouse-optimizer/test_lighthouse_optimizer.py
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

SCRIPT = os.path.abspath(os.path.join(
    os.path.dirname(__file__),
    "..", "..", "lighthouse-optimizer", "scripts", "audit.mjs",
))
checks = []


def check(name, condition, detail=""):
    checks.append(bool(condition))
    status = "PASS" if condition else "FAIL"
    suffix = " - %s" % detail if detail and not condition else ""
    print("  %s %s%s" % (status, name, suffix))


def make_lhr(url, preset, perf_score, lcp_ms, cls_val=0.04, speed_index_ms=1200):
    return {
        "lighthouseVersion": "12.2.0",
        "requestedUrl": url,
        "finalUrl": url,
        "configSettings": {
            "formFactor": preset,
            "throttlingMethod": "simulate",
        },
        "categories": {
            "performance": {"score": perf_score, "auditRefs": [{"id": "speed-index", "weight": 10}]},
            "accessibility": {"score": 0.96, "auditRefs": []},
            "best-practices": {"score": 1.0, "auditRefs": []},
            "seo": {"score": 1.0, "auditRefs": []},
        },
        "audits": {
            "largest-contentful-paint": {"score": perf_score, "numericValue": lcp_ms},
            "cumulative-layout-shift": {"score": 0.98, "numericValue": cls_val},
            "speed-index": {"score": perf_score, "numericValue": speed_index_ms},
        },
    }


def invoke(*args):
    return subprocess.run(
        ["node", SCRIPT, *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def run_node(*args):
    proc = invoke(*args)
    if proc.returncode != 0:
        raise RuntimeError(f"audit.mjs exited {proc.returncode}: {proc.stderr or proc.stdout}")
    return json.loads(proc.stdout)


def main():
    if not shutil.which("node"):
        print("FAIL node binary not found on PATH")
        return 1

    print("Checking %s" % SCRIPT)
    with tempfile.TemporaryDirectory() as tmp:
        before_dir = os.path.join(tmp, "before")
        after_dir = os.path.join(tmp, "after")
        psi_dir = os.path.join(tmp, "psi")
        mismatch_dir = os.path.join(tmp, "mismatch")
        for d in (before_dir, after_dir, psi_dir, mismatch_dir):
            os.makedirs(d)

        url = "https://example.org/landing?token=secret-token-123"
        for idx, (score, lcp, si) in enumerate([(0.72, 3200, 2600), (0.76, 3000, 2400), (0.74, 3100, 2500)], 1):
            with open(os.path.join(before_dir, f"run-{idx}.json"), "w", encoding="utf-8") as fh:
                json.dump(make_lhr(url, "mobile", score, lcp, speed_index_ms=si), fh)

        for idx, (score, lcp, si) in enumerate([(0.98, 1300, 1200), (1.0, 1100, 1000), (0.99, 1200, 1100)], 1):
            with open(os.path.join(after_dir, f"run-{idx}.json"), "w", encoding="utf-8") as fh:
                json.dump(make_lhr(url, "mobile", score, lcp, speed_index_ms=si), fh)

        with open(os.path.join(psi_dir, "psi-desktop.json"), "w", encoding="utf-8") as fh:
            json.dump({"lighthouseResult": make_lhr("https://example.org/landing", "desktop", 0.91, 1750)}, fh)

        with open(os.path.join(mismatch_dir, "run-1.json"), "w", encoding="utf-8") as fh:
            json.dump(make_lhr("https://example.org/login", "mobile", 1.0, 900), fh)

        rep = run_node("report", psi_dir)
        check("PSI report parses desktop performance score", rep["desktop"]["scores"]["performance"]["median"] == 91)

        cmp_res = run_node("compare", before_dir, after_dir)
        check("compare computes median performance delta", cmp_res["mobile"]["medianChange"]["scores"]["performance"] == 25)
        check("compare redacts secret query tokens by default", "secret-token-123" not in json.dumps(cmp_res))

        bad_cmp = invoke("compare", before_dir, mismatch_dir)
        check("compare rejects mismatched finalUrl destinations", bad_cmp.returncode == 1)

        bad_url = invoke("run", "file:///etc/passwd")
        check("run rejects non-HTTP(S) URLs", bad_url.returncode == 1)

    passed = sum(1 for c in checks if c)
    print("%d/%d checks passed" % (passed, len(checks)))
    return 0 if all(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
