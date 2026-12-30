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


def check_poetry_tables(root):
    manifest = root / "pyproject.toml"
    manifest.write_text(
        "[tool.poetry.dependencies]\n"
        'python = ">=3.6,<4.0"\n'
        'path-dep = {path = "../path-dep", develop = true}\n'
        'git-dep = {git = "https://example.com/git-dep.git", rev = "4f2c1ab"}\n'
        'url-dep = {url = "https://example.com/url_dep-1.0-py3-none-any.whl"}\n'
        'dataclasses = {version = "^0.8", python = "<3.7"}\n'
        'typing = {version = "^3.7", markers = "python_version < \'3.5\'"}\n'
        'enum34 = {version = "^1.1", python = "~3.3"}\n'
        "split-pin = [\n"
        '  {version = "1.19.5", python = "<3.8"},\n'
        '  {version = "1.26.4", python = "^3.8"},\n'
        "]\n"
        'futures = {version = "^3.4", python = ">=3.6"}\n'
        'extras-only = {extras = ["cli"]}\n'
        "same-python = [\n"
        '  {version = "1.0.0", python = "^3.8"},\n'
        '  {version = "2.0.0", python = ">=3.8"},\n'
        "]\n"
        "platform-split = [\n"
        '  {version = "1.0", platform = "linux"},\n'
        '  {version = "2.0", platform = "darwin"},\n'
        "]\n"
        "same-platform = [\n"
        '  {version = "1.0", platform = "linux"},\n'
        '  {version = "2.0", platform = "linux"},\n'
        "]\n"
        "numeric-files = [\n"
        '  {file = "1.0.whl", platform = "linux"},\n'
        '  {file = "2.0.whl", platform = "darwin"},\n'
        "]\n"
        'numeric-file-single = {file = "1.0.whl"}\n'
        "wildcard-split = [\n"
        '  {version = "1.0", python = "2.*"},\n'
        '  {version = "2.0", python = "3.*"},\n'
        "]\n",
        encoding="utf-8",
    )
    report = run_json(manifest)
    for package in (
        "path-dep", "git-dep", "url-dep", "dataclasses", "typing", "enum34", "split-pin",
        "platform-split", "numeric-files", "numeric-file-single", "wildcard-split",
    ):
        check(
            "Poetry table for %s has no finding" % package,
            not any(item["package"] == package for item in report["findings"]),
            str(report["findings"]),
        )
    check("Poetry backport active on this Python is still reported",
          finding(report, "abandoned-backport", "futures") is not None)
    check("Poetry table without version or source is still unpinned",
          finding(report, "unpinned", "extras-only") is not None)
    check("Poetry pins that overlap on the same Python still conflict",
          finding(report, "conflicting-constraints", "same-python") is not None)
    check("Poetry same-platform incompatible pins still conflict",
          finding(report, "conflicting-constraints", "same-platform") is not None)
    # Verify union || with comma intersection keeps active backports, while 2.*, <3, and or-markers+python filter inactive ones
    edge_dir = root / "poetry-edges"
    edge_dir.mkdir(exist_ok=True)
    edge_manifest = edge_dir / "pyproject.toml"
    edge_manifest.write_text(
        "[tool.poetry.dependencies]\n"
        'python = ">=3.6,<4.0"\n'
        'futures = {version = "^3.4", python = ">=3.9 || >=3.6,<3.7"}\n'
        'dataclasses = {version = "^0.8", python = "2.*"}\n'
        'typing = {version = "^3.7", python = "<3"}\n'
        'enum34 = {version = "^1.1", python = "<3.7", markers = "sys_platform == \'linux\' or sys_platform == \'darwin\'"}\n'
        "wheel-pair = [\n"
        '  {file = "1.0.whl"},\n'
        '  {file = "2.0.whl"},\n'
        "]\n",
        encoding="utf-8",
    )
    edge_report = run_json(edge_manifest)
    check("Poetry || union with comma intersection keeps active backport",
          finding(edge_report, "abandoned-backport", "futures") is not None, str(edge_report["findings"]))
    check("Poetry wildcard 2.* python constraint filters inactive backport",
          finding(edge_report, "abandoned-backport", "dataclasses") is None, str(edge_report["findings"]))
    check("Poetry major-only <3 python constraint filters inactive backport",
          finding(edge_report, "abandoned-backport", "typing") is None, str(edge_report["findings"]))
    check("Poetry or-markers do not bypass python <3.7 restriction",
          finding(edge_report, "abandoned-backport", "enum34") is None, str(edge_report["findings"]))
    check("Poetry numeric file sources do not trigger exact-pin conflicting-constraints",
          finding(edge_report, "conflicting-constraints", "wheel-pair") is None, str(edge_report["findings"]))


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


def check_package_json_ranges(root):
    """npm reads 18 and 18.x as ranges, so only two different full versions are a conflict.

    Each row is checked against node-semver's loose grammar, which npm applies
    to a registry spec: semver.valid(spec, true) is the pinned version or null.
    """
    pairs = {
        "major": ("18", "18.2.0", False),
        "minor": ("18.2", "18.2.0", False),
        "x-range": ("18.x", "18.2.0", False),
        "star": ("*", "1.2.4", False),
        "caret": ("^1.2.3", "1.2.4", False),
        "tilde": ("~1.2.3", "1.2.4", False),
        "comparators": (">=1.0.0 <2.0.0", "1.2.4", False),
        "hyphen-range": ("1.2.3 - 2.0.0", "1.2.4", False),
        "or-range": ("1.2.3 || 2.0.0", "1.2.4", False),
        "workspace": ("workspace:^", "1.2.4", False),
        "alias": ("npm:pkg@^1.0.0", "1.2.4", False),
        "same-version": ("=1.2.3", "v1.2.3", False),
        "equals-v": ("= v1.2.3", "1.2.3", False),
        "build": ("1.2.3+build.5", "1.2.3", False),
        "two-builds": ("1.2.3+build.5", "1.2.3+build.6", False),
        "same-prerelease": ("v1.2.3-rc.1", "1.2.3-rc.1", False),
        "prerelease-leading-zero": ("=1.2.3-rc.01", "1.2.3-rc.1", False),
        "core-leading-zero": ("01.02.03", "1.2.3", False),
        "empty-prerelease-identifier": ("1.2.3-rc..1", "1.2.3", False),
        "trailing-prerelease-dot": ("1.2.3-rc.", "1.2.4", False),
        "empty-prerelease": ("1.2.3-", "1.2.4", False),
        "empty-build": ("1.2.3+", "1.2.4", False),
        "empty-build-identifier": ("1.2.3+a..b", "1.2.4", False),
        "four-parts": ("1.2.3.4", "1.2.3", False),
        "bad-identifier": ("1.2.3-rc_1", "1.2.4", False),
        "unsafe-integer": ("9007199254740992.0.0", "1.0.0", False),
        "prerelease-without-hyphen": ("1.2.3beta", "1.2.4", False),
        "equals": ("=1.2.3", "1.2.4", True),
        "prerelease": ("1.0.0-beta.1.2", "1.0.0", True),
        "two-prereleases": ("1.2.3-rc.1", "1.2.3-rc.2", True),
        "prerelease-case": ("1.2.3-RC.1", "1.2.3-rc.1", True),
        "numeric-and-text-identifier": ("1.2.3-1", "1.2.3-1a", True),
        "build-on-different-versions": ("1.2.3+build.5", "1.2.4+build.5", True),
    }
    manifest = root / "package.json"
    manifest.write_text(
        json.dumps(
            {
                "dependencies": {name: pair[0] for name, pair in pairs.items()},
                "devDependencies": {name: pair[1] for name, pair in pairs.items()},
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    report = run_json(manifest)
    for name, (left, right, conflict) in pairs.items():
        kind = "conflicting-constraints" if conflict else "duplicate-constraint"
        other = "duplicate-constraint" if conflict else "conflicting-constraints"
        check(
            "npm %s and %s are a %s" % (left, right, kind),
            finding(report, kind, name) is not None and finding(report, other, name) is None,
            str([item for item in report["findings"] if item["package"] == name]),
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


def main():
    print("dependency-doctor eval:")
    with tempfile.TemporaryDirectory(prefix="dependency-doctor-eval-") as temp_dir:
        root = Path(temp_dir)
        check_requirements(root)
        check_pyproject(root)
        check_poetry_tables(root)
        check_version_marker(root)
        check_platform_markers(root)
        check_url_requirements(root)
        check_package_json(root)
        check_package_json_ranges(root)
        check_package_json_peer_dependencies(root)
        check_package_name_punctuation(root)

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
