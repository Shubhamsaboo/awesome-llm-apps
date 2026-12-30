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


def unpinned_lines(report):
    """Return {package: sorted lines} for the unpinned findings of a report."""
    lines = {}
    for item in report.get("findings", []):
        if item.get("kind") == "unpinned":
            lines.setdefault(item["package"], []).append(item["line"])
    return {package: sorted(found) for package, found in lines.items()}


def check_pyproject_line_numbers(root):
    """Each requirement string and each Poetry key is located by itself, not by its line."""
    folder = root / "pyproject-lines"
    folder.mkdir(exist_ok=True)
    manifest = folder / "pyproject.toml"

    manifest.write_text(
        '[project]\n'
        'dependencies = [\n'
        '  " httpx",\n'
        ']\n',
        encoding="utf-8",
    )
    found = unpinned_lines(run_json(manifest))
    check("a requirement string that starts with a space keeps its line", found == {"httpx": [3]}, str(found))

    manifest.write_text(
        '[project]\n'
        'dependencies = [\n'
        '  "httpx==1", "httpx==2",\n'
        '  "httpx==3",\n'
        ']\n',
        encoding="utf-8",
    )
    conflict = finding(run_json(manifest), "conflicting-constraints", "httpx") or {}
    check(
        "two pins on one physical line are both on that line",
        "lines 3, 3." in conflict.get("why", "") and conflict.get("line") == 3,
        str(conflict),
    )

    manifest.write_text(
        '[project]\n'
        'dependencies = [\n'
        '  "httpx", "httpx",\n'
        '  "httpx",\n'
        ']\n',
        encoding="utf-8",
    )
    report = run_json(manifest)
    found = unpinned_lines(report)
    check("a string written three times is located three times", found == {"httpx": [3, 3, 4]}, str(found))
    duplicate = finding(report, "duplicate-constraint", "httpx") or {}
    check("the duplicate names every occurrence", "lines 3, 3, 4 " in duplicate.get("why", ""), str(duplicate))

    manifest.write_text(
        '[project]\n'
        'dependencies = [\n'
        '  # "httpx" moved below\n'
        '  "requests",  # not "httpx"\n'
        '  "pkg @ git+https://example.com/pkg.git#egg=pkg",  # "rich"\n'
        '  "httpx",\n'
        '  "a; extra == \'rich\'",\n'
        '  "rich",\n'
        ']\n'
        '# [tool.poetry.dependencies]\n'
        '# attrs = "*"\n'
        '\n'
        '[tool.poetry.dependencies]\n'
        'celery = {version = "*", extras = ["redis"]}  # redis = "*"\n'
        'redis = "*"\n'
        'attrs = "*"\n',
        encoding="utf-8",
    )
    found = unpinned_lines(run_json(manifest))
    expected = {"requests": [4], "httpx": [6], "a": [7], "rich": [8], "celery": [14], "redis": [15], "attrs": [16]}
    check("comments, markers, extras and URL fragments do not move a line", found == expected, str(found))

    manifest.write_text(
        'project.name = "demo"\n'
        'project.keywords = ["tomli"]\n'
        'project.optional-dependencies.dev = ["httpx"]\n'
        'project.dependencies = [\n'
        '  "httpx",\n'
        "  'requests',\n"
        '  """\\\n'
        '    tomli\\\n'
        '  """,\n'
        '  "colorama; sys_platform == \\"win32\\"",\n'
        ']\n'
        '\n'
        '[tool.poetry.dependencies]\n'
        'python = "^3.9"\n'
        '"zope.interface" = "*"\n'
        '\n'
        '[tool.poetry.dependencies.rich]\n'
        'version = "*"\n',
        encoding="utf-8",
    )
    found = unpinned_lines(run_json(manifest))
    expected = {
        "httpx": [3, 5], "requests": [6], "tomli": [8], "colorama": [10],
        "zope-interface": [15], "rich": [17],
    }
    check("dotted keys, every string form and Poetry sub-tables are located", found == expected, str(found))

    manifest.write_text(
        '[project]\n'
        'name = "demo"\n'
        'optional-dependencies = { dev = ["httpx"], docs = ["sphinx"] }\n'
        '\n'
        '[tool.poetry]\n'
        'dependencies = { rich = "*", attrs = "*" }\n',
        encoding="utf-8",
    )
    found = unpinned_lines(run_json(manifest))
    expected = {"httpx": [3], "sphinx": [3], "rich": [6], "attrs": [6]}
    check("an inline table is located on the line that holds it", found == expected, str(found))


def check_package_json_line_numbers(root):
    """package.json lines survive CR and CRLF files, split keys and repeated keys."""
    folder = root / "package-lines"
    folder.mkdir(exist_ok=True)
    manifest = folder / "package.json"
    text = '{\n  "dependencies": {\n    "requests": "*",\n    "flask": "*"\n  }\n}\n'
    for label, newline in (("LF", "\n"), ("CRLF", "\r\n"), ("CR", "\r")):
        manifest.write_bytes(text.replace("\n", newline).encode("utf-8"))
        found = unpinned_lines(run_json(manifest))
        check("package.json with %s newlines keeps its line numbers" % label,
              found == {"requests": [3], "flask": [4]}, str(found))

    manifest.write_text(
        '{\n'
        '  "dependencies": {\n'
        '    "a": "1.0.0",\n'
        '    "b"\n'
        '      : "*",\n'
        '    "a": "*",\n'
        '    "c": "*"\n'
        '  }\n'
        '}\n',
        encoding="utf-8",
    )
    found = unpinned_lines(run_json(manifest))
    check("a split key and a repeated key are located where JSON reads them",
          found == {"b": [4], "a": [6], "c": [7]}, str(found))

    # One pass over the file: 100,000 keys take well under a second, while
    # recounting the file from its start for each key takes about a minute.
    dependencies = {"package-%d" % number: "1.0.0" for number in range(100000)}
    dependencies["last"] = "*"
    manifest.write_text(json.dumps({"dependencies": dependencies}, indent=2), encoding="utf-8")
    try:
        result = subprocess.run(
            [sys.executable, str(SCRIPT), str(manifest), "--json"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        located = [(item["package"], item["line"]) for item in json.loads(result.stdout)["findings"]]
    except (subprocess.TimeoutExpired, ValueError, KeyError) as error:
        located = repr(error)[:200]
    check("a package.json with 100,000 dependencies is located in one pass",
          located == [("last", 100003)], str(located))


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
        check_package_json_peer_dependencies(root)
        check_package_name_punctuation(root)
        check_line_numbers(root)
        check_pyproject_line_numbers(root)
        check_package_json_line_numbers(root)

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
