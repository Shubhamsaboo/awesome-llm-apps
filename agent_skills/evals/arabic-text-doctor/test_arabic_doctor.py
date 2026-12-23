#!/usr/bin/env python3
"""
Executable eval for arabic-text-doctor. Builds Arabic inputs in a temporary
directory (invisible characters are written as escapes, so the fixtures stay
reviewable), runs the CLI, and checks findings, fixes and protected regions.

    python3 agent_skills/evals/arabic-text-doctor/test_arabic_doctor.py

Python stdlib only, no network.
"""

import json
import os
import subprocess
import sys
import tempfile

SCRIPT = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "..", "..", "arabic-text-doctor", "scripts", "arabic_doctor.py",
)

checks = []


def check(name, ok, detail=""):
    checks.append(ok)
    suffix = ": %s" % detail if detail and not ok else ""
    print("  %s %s%s" % ("PASS" if ok else "FAIL", name, suffix))


def run(*args, stdin=None):
    data = stdin.encode("utf-8") if stdin is not None else None
    p = subprocess.run([sys.executable, SCRIPT] + list(args), input=data,
                       capture_output=True)
    return (p.returncode, p.stdout.decode("utf-8"), p.stderr.decode("utf-8"))


def rules_of(text, *extra):
    code, out, _ = run("check", "-", "--json", *extra, stdin=text)
    data = json.loads(out)
    return code, sorted({f["rule"] for f in data["files"][0]["findings"]}), data


CLEAN = (
    "# مرحبا بكم\n\n"
    "هذا مشروع صغير\u060c "
    "وهو يعمل بشكل جيد. "
    "هل تريد المزيد\u061f\n\n"
    "استخدم `pip install foo, bar` ثم افتح "
    "https://example.com/a?b=1,2 واقرأ GPT-4 في 2025.\n"
)

print("clean document")
code, rules, _ = rules_of(CLEAN)
check("no findings on clean text", rules == [] and code == 0, str(rules))

print("detection")
cases = {
    "AR001": "السلام \ufedf\ufe8e\ufee3",
    "AR002": "العرب\u06ccة هذه",
    "AR003": "م\u0640\u0640رحبا بكم",
    "AR004": "مرحبا\u200bبكم جميعا",
    "AR005": "مرحبا \u202eبكم جميعا",
    "AR006": "عددهم 12 وعمره \u0661\u0662 سنة",
    "AR007": "مرحبا, كيف الحال",
    "AR008": "مرحبا \u060c كيف الحال",
    "AR009": "مرحبا\u060cكيف الحال",
    "AR010": "كاااااف جدا",
    "AR011": "مرحبا \u064e بكم",
    "AR012": "استخدماAPI هنا",
}
for rule, text in cases.items():
    _, found, _ = rules_of(text)
    check("%s detected" % rule, rule in found, str(found))

print("severity and exit codes")
code, _, _ = rules_of(cases["AR010"])
check("info-only finding exits 0 by default", code == 0)
code, _, _ = rules_of(cases["AR010"], "--fail-on", "info")
check("--fail-on info exits 1", code == 1)
code, _, _ = rules_of(cases["AR007"])
check("warn finding exits 1", code == 1)
code, found, _ = rules_of(cases["AR007"], "--ignore", "AR007")
check("--ignore silences a rule", "AR007" not in found and code == 0)
code, _, err = run("check", "-", "--ignore", "AR999", stdin="x")
check("unknown rule id is rejected", code != 0)

print("protected regions")
protected = (
    "مرحبا\n\n```\nمرحبا, "
    "\u06cc\u06cc \u0640\u0640 \u0661\u0662 12\n```\n\n"
    "انظر `مرحبا,` و "
    "[رابط](http://x.com/\u06cc,) و <a href=\"x\u06cc,\">z</a>\n"
)
_, found, _ = rules_of(protected)
check("code, links and tags are skipped", found == [], str(found))
code, out, _ = run("fix", "-", stdin=protected)
check("fix leaves protected text byte-identical", out == protected)

print("fixes")
dirty = (
    "مرحبا, كيف الحال "
    "\u061f العرب\u06ccة\u060cهذه "
    "م\u0640\u0640رحبا \ufedf\ufe8e\ufee3 "
    "السلام\u200bعليكم "
    "\u0662\u0663 أو 45 GPT-4 `a,b`\n"
)
with tempfile.TemporaryDirectory() as tmp:
    path = os.path.join(tmp, "dirty.md")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(dirty)
    code, out, _ = run("fix", path)
    check("fix prints and does not write", open(path, encoding="utf-8").read() == dirty)
    expect = (
        "مرحبا\u060c كيف الحال\u061f "
        "العربية\u060c هذه "
        "مرحبا لام "
        "السلامعليكم "
        "\u0662\u0663 أو 45 GPT-4 `a,b`\n"
    )
    check("mechanical fixes applied exactly", out == expect, repr(out))
    _, found, _ = rules_of(out)
    check("fixed output has no warn-level findings",
          not {"AR001", "AR002", "AR004", "AR007", "AR008", "AR009"} & set(found), str(found))
    code, out2, _ = run("fix", "-", stdin=out)
    check("fix is idempotent", out2 == out)
    code, out, _ = run("fix", path, "--digits", "western")
    check("--digits western converts Arabic-Indic digits",
          "23 أو 45" in out and "GPT-4" in out, repr(out))
    code, out, _ = run("fix", path, "--digits", "arabic-indic")
    check("--digits arabic-indic converts Western digits and keeps GPT-4",
          "\u0664\u0665" in out and "GPT-4" in out, repr(out))
    code, out, _ = run("fix", path, "--diff")
    check("--diff shows a unified diff", out.startswith("--- a/") and "+++ b/" in out)
    run("fix", path, "--write")
    check("--write modifies the file", open(path, encoding="utf-8").read() != dirty)
    code, out, _ = run("check", tmp)
    check("directory scan finds the file", "dirty.md" in out)

print("legit ligature and marks")
_, found, _ = rules_of("\ufdfd الله\u064f أكبر ب\u0640Python")
check("basmala, diacritics and tatweel before Latin are not flagged",
      "AR001" not in found and "AR011" not in found and "AR003" not in found, str(found))

print("regressions found in review")
_, out, _ = run("fix", "-", stdin="\u0645\u0640\u200b\u0631\u062d\u0628\u0627")
check("tatweel next to a zero-width char is fixed in one run", out == "\u0645\u0631\u062d\u0628\u0627", repr(out))
_, out, _ = run("fix", "-", stdin="\u0645\u0631\u062d\u0628\u0627, \u0643\u064a\u0641\r\n\u0627\u0644\u062d\u0627\u0644\r\n")
check("CRLF line endings are preserved", out.count("\r\n") == 2, repr(out))
_, out, _ = run("fix", "-", stdin="\ufd3e")
check("ornate parenthesis is neither reported nor changed", out == "\ufd3e")
_, found, _ = rules_of("\u0628\u0627\u0644\u0640Python")
check("tatweel before Latin is not reported as glued", "AR012" not in found, str(found))

if all(checks):
    print("\nAll %d checks passed." % len(checks))
    sys.exit(0)
print("\n%d of %d checks FAILED." % (checks.count(False), len(checks)))
sys.exit(1)
