#!/usr/bin/env python3
"""Deterministic, offline eval for the dependency-doctor skill.

The eval writes isolated manifests in a temporary directory, runs the skill's
CLI, and checks its classifications and JSON contract. It uses only the Python
standard library and never enables the optional online PyPI check.
"""

# SPDX-License-Identifier: Apache-2.0

import codecs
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
        "example==1.2\n"
        "example==1.2.0.0\n"
        "other==1.2\n"
        "other==1.2.0.1\n"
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

    check_finding(report, "duplicate-constraint", "example", "medium", "one")
    check_finding(report, "conflicting-constraints", "other", "high", "choose")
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


def check_byte_order_marks(root):
    """pip reads UTF-8 and UTF-16 with a byte order mark, npm reads UTF-8 with one."""
    requirements = "requests\r\nflask\r\n"
    package_json = '{"dependencies": {"requests": "*", "flask": "*"}}\n'
    for name, text, encoding, mark in (
        ("requirements.txt", requirements, "utf-8", codecs.BOM_UTF8),
        ("requirements.txt", requirements, "utf-16-le", codecs.BOM_UTF16_LE),
        ("requirements.txt", requirements, "utf-16-be", codecs.BOM_UTF16_BE),
        ("package.json", package_json, "utf-8", codecs.BOM_UTF8),
    ):
        manifest = root / encoding / name
        manifest.parent.mkdir(exist_ok=True)
        manifest.write_bytes(mark + text.encode(encoding))
        report = run_json(manifest)
        check(
            "%s with a %s byte order mark is read whole" % (name, encoding),
            finding(report, "unpinned", "requests") and finding(report, "unpinned", "flask"),
            str(report["findings"]),
        )
        lines = [1, 2] if name == "requirements.txt" else [1, 1]
        check(
            "%s with a %s byte order mark keeps its line numbers" % (name, encoding),
            [item["line"] for item in report["findings"]] == lines,
            str(report["findings"]),
        )

    for mark in (codecs.BOM_UTF8, codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE):
        manifest = root / "mark-only" / "requirements.txt"
        manifest.parent.mkdir(exist_ok=True)
        manifest.write_bytes(mark)
        check(
            "requirements.txt holding only the mark %r is an empty manifest" % mark,
            run_json(manifest).get("summary", {}).get("total") == 0,
        )


def run_refused(manifest):
    """Run the doctor on a manifest it must refuse; return its stderr, or None if it did not refuse."""
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(manifest), "--json"],
        capture_output=True,
        text=True,
        timeout=10,
    )
    refused = result.returncode == 2 and not result.stdout.strip() and "Traceback" not in result.stderr
    return result.stderr if refused else None


def check_unsupported_byte_order_marks(root):
    """A mark the owning tool cannot read is refused by name, never read as another encoding.

    The UTF-32 LE mark begins with the UTF-16 LE mark, so it must be recognised first.
    """
    texts = {
        "requirements.txt": "requests\nflask\n",
        "package.json": '{"dependencies": {"requests": "*", "flask": "*"}}\n',
        "pyproject.toml": '[project]\ndependencies = [\n  "httpx",\n]\n',
    }
    cases = [(name, "UTF-32", "utf-32-le", codecs.BOM_UTF32_LE) for name in texts]
    cases += [(name, "UTF-32", "utf-32-be", codecs.BOM_UTF32_BE) for name in texts]
    for name in ("package.json", "pyproject.toml"):
        cases.append((name, "UTF-16", "utf-16-le", codecs.BOM_UTF16_LE))
        cases.append((name, "UTF-16", "utf-16-be", codecs.BOM_UTF16_BE))
    cases.append(("pyproject.toml", "UTF-8", "utf-8", codecs.BOM_UTF8))
    for name, family, encoding, mark in cases:
        manifest = root / ("refused-" + encoding) / name
        manifest.parent.mkdir(exist_ok=True)
        manifest.write_bytes(mark + texts[name].encode(encoding))
        stderr = run_refused(manifest)
        check(
            "%s with a %s byte order mark is refused by name" % (name, encoding),
            stderr is not None
            and "a %s byte order mark is not supported in %s" % (family, name) in stderr,
            str(stderr),
        )


def check_damaged_encodings(root):
    """Bytes that do not decode stop the run with the file name instead of a partial report."""
    utf16 = "requests\nflask\n".encode("utf-16-le")
    cases = (
        ("requirements.txt", "truncated UTF-16", codecs.BOM_UTF16_LE + utf16[:-1]),
        ("requirements.txt", "an unpaired UTF-16 surrogate", codecs.BOM_UTF16_LE + b"\x00\xd8" + utf16),
        ("requirements.txt", "invalid UTF-8 after the mark", codecs.BOM_UTF8 + b"requests\n\xff\xfe\n"),
        ("requirements.txt", "invalid UTF-8", b"caf\xe9==1.0\n"),
        ("package.json", "invalid UTF-8", b'{"dependencies": {"caf\xe9": "*"}}\n'),
        ("pyproject.toml", "invalid UTF-8", b'[project]\ndependencies = ["caf\xe9"]\n'),
    )
    for index, (name, label, data) in enumerate(cases):
        manifest = root / ("damaged-%d" % index) / name
        manifest.parent.mkdir(exist_ok=True)
        manifest.write_bytes(data)
        stderr = run_refused(manifest)
        check(
            "%s with %s is refused" % (name, label),
            stderr is not None and "could not read %s" % manifest in stderr,
            str(stderr),
        )


def check_newline_styles(root):
    """CRLF and CR-only files report the same lines as LF files."""
    texts = {
        "requirements.txt": ("# pinned elsewhere\nrequests\nflask\n", {"requests": 2, "flask": 3}),
        "package.json": ('{\n  "dependencies": {\n    "requests": "*",\n    "flask": "*"\n  }\n}\n', {"requests": 3, "flask": 4}),
        "pyproject.toml": ('[project]\ndependencies = [\n  "requests",\n  "flask",\n]\n', {"requests": 3, "flask": 4}),
    }
    for label, newline in (("LF", "\n"), ("CRLF", "\r\n"), ("CR", "\r")):
        for name, (text, lines) in texts.items():
            manifest = root / ("newline-" + label) / name
            manifest.parent.mkdir(exist_ok=True)
            manifest.write_bytes(text.replace("\n", newline).encode("utf-8"))
            report = run_json(manifest)
            found = {item["package"]: item["line"] for item in report["findings"] if item["kind"] == "unpinned"}
            check("%s with %s newlines keeps its line numbers" % (name, label), found == lines, str(found))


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


def check_continued_requirements(root):
    manifest = root / "continued-requirements.txt"
    manifest.write_text(
        'typing; \\\n'
        '    python_version < "3.5"\n'
        'dataclasses==0.8; python_version < "3.7" \\\n'
        '    --hash=sha256:abc \\\n'
        '    --hash=sha256:def\n'
        'requests==\\\n'
        '2.32.3\n'
        '# a comment ending in a backslash \\\n'
        'urllib3 \\\n'
        '    ; python_version >= "3.7"\n'
        'httpx\n'
        'requests==\\\\\n'
        '2.32.3\n',
        encoding="utf-8",
    )
    report = run_json(manifest)
    check("continued markers and hash options keep backports inactive",
          not any(f["package"] in {"typing", "dataclasses"} for f in report["findings"]))
    check("single and doubled continuation backslashes give the same pin",
          finding(report, "duplicate-constraint", "requests") is not None
          and finding(report, "conflicting-constraints", "requests") is None,
          str(report["findings"]))
    check("continued requirements use the first source line and keep later line numbers",
          unpinned_lines(report) == {"urllib3": [9], "httpx": [11]}, str(report["findings"]))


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


def check_package_json_optional_dependencies(root):
    manifest = root / "package.json"
    manifest.write_text(
        json.dumps(
            {
                "dependencies": {"chalk": "4.1.2", "debug": "*", "kleur": "4.1.5"},
                "optionalDependencies": {"chalk": "5.3.0", "debug": "4.3.4", "kleur": "*"},
            },
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    report = run_json(manifest)
    check(
        "npm checks only the optional version of an overridden dependency",
        [(item["kind"], item["package"], item["line"]) for item in report["findings"]]
        == [("unpinned", "kleur", 10)],
        str(report["findings"]),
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
        check_byte_order_marks(root)
        check_unsupported_byte_order_marks(root)
        check_damaged_encodings(root)
        check_newline_styles(root)
        check_pyproject(root)
        check_poetry_tables(root)
        check_version_marker(root)
        check_continued_requirements(root)
        check_platform_markers(root)
        check_url_requirements(root)
        check_package_json(root)
        check_package_json_ranges(root)
        check_package_json_optional_dependencies(root)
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
