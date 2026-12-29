#!/usr/bin/env python3
"""Deterministic, offline eval for the dependency-doctor skill.

The eval writes isolated manifests in a temporary directory, runs the skill's
CLI, and checks its classifications and JSON contract. It uses only the Python
standard library and never enables the optional online PyPI check.
"""

# SPDX-License-Identifier: Apache-2.0

import json
import subprocess
import sys
import tempfile
from pathlib import Path


SCRIPT = (
    Path(__file__).resolve().parents[2]
    / "dependency-doctor"
    / "scripts"
    / "dep_doctor.py"
)
CHECKS = []


def check(name, condition, detail=""):
    """Record one assertion while keeping the full eval running."""
    CHECKS.append(bool(condition))
    suffix = "" if condition or not detail else ": " + detail
    print("  %s %s%s" % ("PASS" if condition else "FAIL", name, suffix))


def run_json(manifest):
    """Run the doctor offline and return its parsed JSON report."""
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(manifest), "--json"],
        capture_output=True,
        text=True,
        timeout=10,
    )
    check(
        "%s exits successfully" % manifest.name,
        result.returncode == 0,
        result.stderr.strip() or result.stdout.strip(),
    )
    if result.returncode != 0:
        return {"file": str(manifest), "findings": [], "summary": {}}
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as error:
        check("%s emits valid JSON" % manifest.name, False, str(error))
        return {"file": str(manifest), "findings": [], "summary": {}}


def finding(report, kind, package):
    """Return the first matching finding, if present."""
    return next(
        (
            item
            for item in report.get("findings", [])
            if item.get("kind") == kind and item.get("package") == package
        ),
        None,
    )


def finding_count(report, kinds, package):
    """Return the number of findings for a package in the supplied kinds."""
    return sum(
        item.get("kind") in kinds and item.get("package") == package
        for item in report.get("findings", [])
    )


def check_finding(report, kind, package, severity, fix_fragment):
    """Assert classification, severity, location, explanation, and fix."""
    item = finding(report, kind, package)
    check("%s classifies %s" % (kind, package), item is not None)
    if item is None:
        return
    check("%s severity is %s" % (kind, severity), item["severity"] == severity)
    check("%s has a source line" % kind, isinstance(item["line"], int) and item["line"] > 0)
    check("%s explains why" % kind, bool(item["why"].strip()))
    check("%s suggests a fix" % kind, fix_fragment.lower() in item["fix"].lower())


def check_requirements(root):
    manifest = root / "requirements.txt"
    manifest.write_text(
        "pathlib==1.0.1\n"
        "enum34==1.1.10\n"
        "requests\n"
        "requests\n"
        "urllib3==1.26.18\n"
        "urllib3==2.2.2\n"
        "-r shared-requirements.txt\n"
        "# a comment is not a dependency\n",
        encoding="utf-8",
    )
    report = run_json(manifest)

    check("report names the input file", report.get("file") == str(manifest))
    check_finding(report, "abandoned-backport", "pathlib", "high", "remove")
    check(
        "known backports do not also produce stdlib-shadowing findings",
        finding_count(report, {"stdlib-shadowing", "abandoned-backport"}, "pathlib") == 1,
    )
    check_finding(report, "abandoned-backport", "enum34", "high", "remove")
    check_finding(report, "unpinned", "requests", "medium", "pin")
    check_finding(report, "duplicate-constraint", "requests", "medium", "one")
    check_finding(report, "conflicting-constraints", "urllib3", "high", "choose")

    required = {"severity", "kind", "package", "line", "why", "fix"}
    check(
        "every finding follows the JSON contract",
        all(set(item) == required for item in report.get("findings", [])),
    )
    summary = report.get("summary", {})
    check("summary total matches findings", summary.get("total") == len(report.get("findings", [])))
    check("offline mode is recorded", summary.get("online") is False)
    check(
        "requirements directives are ignored",
        all(item.get("package") != "shared-requirements.txt" for item in report.get("findings", [])),
    )


def check_pyproject(root):
    manifest = root / "pyproject.toml"
    manifest.write_text(
        "[project]\n"
        "dependencies = [\n"
        "  \"typing==3.7.4.3\",\n"
        "  \"httpx\",\n"
        "]\n"
        "[tool.poetry.dependencies]\n"
        "python = \"^3.11\"\n"
        "rich = \"^13.0\"\n"
        "dataclasses = \"*\"\n",
        encoding="utf-8",
    )
    report = run_json(manifest)
    check_finding(report, "abandoned-backport", "typing", "high", "remove")
    check_finding(report, "unpinned", "httpx", "medium", "pin")
    check("Poetry range is treated as a constraint", finding(report, "unpinned", "rich") is None)
    check_finding(report, "unpinned", "dataclasses", "medium", "do not add")
    check(
        "Poetry backports produce one root-cause finding",
        finding_count(report, {"stdlib-shadowing", "abandoned-backport"}, "dataclasses") == 1,
    )


def check_version_marker(root):
    manifest = root / "guarded-requirements.txt"
    manifest.write_text(
        "dataclasses; python_version < \"3.7\"\n",
        encoding="utf-8",
    )
    report = run_json(manifest)
    check(
        "inactive Python-version backport marker is respected",
        not report.get("findings"),
    )


def check_platform_markers(root):
    manifest = root / "platform-requirements.txt"
    manifest.write_text(
        "torch==2.1.0; platform_system == \"Linux\"\n"
        "torch==2.0.0; platform_system == \"Darwin\"\n"
        "requests==2.31.0; platform_system == \"Linux\"\n"
        "requests==2.32.0; platform_system == \"Linux\"\n",
        encoding="utf-8",
    )
    report = run_json(manifest)
    check(
        "platform-split pins are not conflicts",
        finding(report, "conflicting-constraints", "torch") is None,
    )
    check_finding(report, "conflicting-constraints", "requests", "high", "choose")


def check_url_requirements(root):
    manifest = root / "url-requirements.txt"
    manifest.write_text(
        "git+https://github.com/example/alpha.git@v1.0#egg=alpha\n"
        "git+https://github.com/example/beta.git@v2.0#egg=beta\n"
        "http://example.com/packages/gamma-1.0.tar.gz\n",
        encoding="utf-8",
    )
    report = run_json(manifest)
    check(
        "URL schemes are not read as package names",
        all(item.get("package") not in {"git", "http"} for item in report.get("findings", [])),
    )
    check("distinct URL requirements are not duplicates", not report.get("findings"))


def check_package_json(root):
    manifest = root / "package.json"
    manifest.write_text(
        json.dumps({"dependencies": {"left-pad": "*", "chalk": "5.3.0"}}, indent=2) + "\n",
        encoding="utf-8",
    )
    report = run_json(manifest)
    check_finding(report, "unpinned", "left-pad", "medium", "pin")
    check(
        "exact npm version is not called unpinned",
        finding(report, "unpinned", "chalk") is None,
    )


def check_package_json_peer_dependencies(root):
    manifest = root / "package.json"
    manifest.write_text(
        json.dumps(
            {
                "dependencies": {
                    "dependency-dev-duplicate": "^1.0.0",
                    "dependency-peer-duplicate": "^2.0.0",
                    "three-section-duplicate": "^3.0.0",
                },
                "devDependencies": {
                    "peer-dev-ranges": "^18.2.0",
                    "peer-dev-pins": "18.3.1",
                    "dependency-dev-duplicate": "^1.1.0",
                    "three-section-duplicate": "^3.1.0",
                },
                "peerDependencies": {
                    "peer-dev-ranges": "^18.0.0",
                    "peer-dev-pins": "18.2.0",
                    "dependency-peer-duplicate": "^2.1.0",
                    "three-section-duplicate": "^3.2.0",
                },
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    report = run_json(manifest)
    duplicate_kinds = {"duplicate-constraint", "conflicting-constraints"}
    check(
        "peer and dev ranges are not duplicates",
        finding_count(report, duplicate_kinds, "peer-dev-ranges") == 0,
    )
    check(
        "peer and dev exact pins are not conflicts",
        finding_count(report, duplicate_kinds, "peer-dev-pins") == 0,
    )
    check_finding(
        report,
        "duplicate-constraint",
        "dependency-dev-duplicate",
        "medium",
        "one",
    )
    check_finding(
        report,
        "duplicate-constraint",
        "dependency-peer-duplicate",
        "medium",
        "one",
    )
    check_finding(
        report,
        "duplicate-constraint",
        "three-section-duplicate",
        "medium",
        "one",
    )


def check_package_name_punctuation(root):
    manifest = root / "package.json"
    manifest.write_text(json.dumps({"dependencies": {
        "example-name": "1.0.0", "example.name": "2.0.0", "example_name": "3.0.0",
        "@scope/another.name": "*",
    }}), encoding="utf-8")
    report = run_json(manifest)
    check(
        "distinct npm punctuation does not produce duplicate or conflicting constraints",
        not any(item["kind"] in {"duplicate-constraint", "conflicting-constraints"}
                for item in report["findings"]),
        str(report["findings"]),
    )
    check("npm findings preserve the published name",
          finding(report, "unpinned", "@scope/another.name") is not None)

    requirements = root / "normalized-requirements.txt"
    requirements.write_text("example.name==1.0.0\nexample_name==2.0.0\n", encoding="utf-8")
    check("Python package aliases still share a normalized name",
          finding(run_json(requirements), "conflicting-constraints", "example-name") is not None)


def check_line_numbers(root):
    """A finding points to the dependency, not to another place with the same name."""
    manifest = root / "package.json"
    manifest.write_text(
        json.dumps(
            {
                "name": "demo",
                "description": "A react dashboard",
                "keywords": ["vite"],
                "scripts": {"lint": "eslint .", "build": "vite build"},
                "devDependencies": {"eslint": "latest", "vite": "*", "zod": "3.1.0"},
                "dependencies": {"react": "*", "zod": "3.0.0"},
                "overrides": {"react": {"scheduler": "*"}},
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    source = manifest.read_text(encoding="utf-8").splitlines()
    report = run_json(manifest)
    for package, line in (("react", '"react": "*"'), ("eslint", '"eslint": "latest"'), ("vite", '"vite": "*"')):
        item = finding(report, "unpinned", package) or {}
        check(
            "package.json line of %s" % package,
            line in source[item.get("line", 1) - 1],
            "line %s" % item.get("line"),
        )
    conflict = finding(report, "conflicting-constraints", "zod") or {}
    zod = [number for number, line in enumerate(source, 1) if '"zod"' in line]
    check(
        "package.json lines of a conflict follow the sections",
        "lines %d, %d." % (zod[1], zod[0]) in conflict.get("why", "") and conflict.get("line") == zod[0],
        str(conflict),
    )

    manifest = root / "pyproject.toml"
    manifest.write_text(
        '[project]\n'
        'name = "demo"\n'
        'description = "A fastapi service"\n'
        'keywords = [\n'
        '  "httpx",\n'
        ']\n'
        'dependencies = [\n'
        '  "colorama; sys_platform == \\"win32\\"",\n'
        '  "fastapi",  # the web framework\n'
        '  "uvicorn[standard]",\n'
        ']\n'
        'scripts = { httpx = "demo:main" }\n'
        '\n'
        '[project.optional-dependencies]\n'
        'client = ["httpx"]\n'
        '\n'
        '[tool.black]\n'
        'line-length = 100\n'
        '\n'
        '[tool.poetry.dependencies]\n'
        'black = "*"\n',
        encoding="utf-8",
    )
    report = run_json(manifest)
    for package, line in (("colorama", 8), ("fastapi", 9), ("uvicorn", 10), ("httpx", 15), ("black", 21)):
        item = finding(report, "unpinned", package) or {}
        check("pyproject.toml line of %s" % package, item.get("line") == line, "line %s" % item.get("line"))


def main():
    print("dependency-doctor eval:")
    with tempfile.TemporaryDirectory(prefix="dependency-doctor-eval-") as temp_dir:
        root = Path(temp_dir)
        check_requirements(root)
        check_pyproject(root)
        check_version_marker(root)
        check_platform_markers(root)
        check_url_requirements(root)
        check_package_json(root)
        check_package_json_peer_dependencies(root)
        check_package_name_punctuation(root)
        check_line_numbers(root)

    print()
    passed = sum(CHECKS)
    if passed == len(CHECKS):
        print("PASS: %d/%d checks" % (passed, len(CHECKS)))
        return 0
    print("FAIL: %d/%d checks passed" % (passed, len(CHECKS)))
    return 1


if __name__ == "__main__":
    sys.exit(main())


def test_dependency_doctor_eval():
    """Expose the standalone eval harness to pytest."""
    assert main() == 0
