#!/usr/bin/env python3
"""
Executable eval for scope-creep-detector. Builds a temporary git repository,
creates a deliberately mixed diff, and checks the deterministic classifier.

    python3 agent_skills/evals/scope-creep-detector/test_scope_creep.py

The fixture contains an in-scope parser fix plus an unrelated CI edit, a new
dependency, and a public API rename. It uses only git and the Python stdlib.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

try:
    import tomllib
except ImportError:  # Python 3.10 and older
    tomllib = None


SCRIPT = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "..",
    "..",
    "scope-creep-detector",
    "scripts",
    "scope_creep.py",
)

checks = []


def check(name, ok, detail=""):
    checks.append(ok)
    suffix = ": %s" % detail if detail and not ok else ""
    print("  %s %s%s" % ("PASS" if ok else "FAIL", name, suffix))


def check_git_settings(root):
    """The report must not depend on how the user's git prints a diff."""
    print("git settings:")

    def staged_report(repo):
        command = [sys.executable, SCRIPT, "--repo", repo, "--staged", "--intent", "parser", "--json"]
        return subprocess.run(command, capture_output=True, text=True).stdout

    def git(*args):
        subprocess.run(["git", *args], cwd=root, check=True)

    write(root, "b/notes.txt", "a folder with the name of a diff prefix\n")
    git("add", "--all")
    git("rm", "-q", "--cached", ".gitattributes")
    git("update-index", "--add", "--cacheinfo", "160000,%s,vendor/lib" % ("1" * 40))  # a submodule
    repos = root, os.path.join(root, "src")
    expected = [staged_report(repo) for repo in repos]
    paths = [item["path"] for item in json.loads(expected[0])["likely_creep"]]
    staged = {".gitattributes", ".github/workflows/ci.yml", "b/notes.txt", "vendor/lib"}
    check("staged report has the new, changed and deleted paths", staged <= set(paths), paths)
    for key, value in (
        ("diff.mnemonicPrefix", "true"), ("diff.noprefix", "true"), ("diff.srcPrefix", "old/"), ("diff.dstPrefix", "new/"),
        ("diff.relative", "true"), ("diff.submodule", "log"), ("color.ui", "always"), ("color.diff", "always"),
    ):
        git("config", key, value)
        check("%s=%s does not change the report" % (key, value), [staged_report(repo) for repo in repos] == expected)
        git("config", "--unset", key)


def write(root, path, content):
    target = os.path.join(root, path)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "w", encoding="utf-8") as handle:
        handle.write(content)


# In these files the new dependency, kleur, is more than three lines (the default
# diff context) below its heading. The change also adds an entry that looks the
# same outside the dependencies.
LONG_NAMES = ["axios", "chalk", "express", "jinja2", "lodash", "pino", "react", "uuid"]


def long_package_json(indent, changed):
    names = sorted(LONG_NAMES + ["kleur"] * changed)
    manifest = {
        "dependencies": {name: "^1.0.0" for name in names},
        "config": {name: "1.0.0" for name in ["a", "b", "c", "d"] + ["decoy"] * changed + ["e"]},
    }
    return json.dumps(manifest, indent=indent) + "\n"


def long_pep621(changed):
    names = sorted(LONG_NAMES + ["kleur"] * changed)
    keywords = ["a", "b", "c", "d"] + ["decoy"] * changed + ["e"]
    return "[project]\ndependencies = [\n%s]\nkeywords = [\n%s]\n" % (
        "".join('  "%s>=1",\n' % name for name in names),
        "".join('  "%s",\n' % name for name in keywords),
    )


def long_poetry(changed):
    names = sorted(LONG_NAMES + ["kleur"] * changed)
    scripts = ["a", "b", "c", "d"] + ["decoy"] * changed + ["e"]
    return "[tool.poetry.dependencies]\n%s\n[tool.poetry.scripts]\n%s" % (
        "".join('%s = "^1"\n' % name for name in names),
        "".join('%s = "app:main"\n' % name for name in scripts),
    )


LONG_MANIFESTS = {
    "long/package.json": lambda changed: long_package_json(2, changed),
    "long/four-spaces/package.json": lambda changed: long_package_json(4, changed),
    "long/tabs/package.json": lambda changed: long_package_json("\t", changed),
    "long/pep621/pyproject.toml": long_pep621,
    "long/poetry/pyproject.toml": long_poetry,
}


def build_repo(root):
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.email", "scope-eval@example.com"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.name", "scope eval"], cwd=root, check=True)

    write(
        root,
        "src/parser.py",
        "def parse_payload(payload):\n"
        "    return payload[\"value\"]\n",
    )
    write(
        root,
        "src/public_api.py",
        "def load_record(record):\n"
        "    return record\n"
        "\n"
        "def _normalize_record(record):\n"
        "    return record\n",
    )
    write(root, "requirements.txt", "click==8.1.7\n")
    write(
        root,
        "package.json",
        "{\n"
        "  \"dependencies\": {\n"
        "    \"chalk\": \"5.3.0\"\n"
        "  }\n"
        "}\n",
    )
    write(
        root,
        "pyproject.toml",
        "[project]\n"
        "dependencies = [\n"
        "  \"click==8.1.7\",\n"
        "]\n",
    )
    for path, content in LONG_MANIFESTS.items():
        write(root, path, content(changed=False))
    write(root, ".gitattributes", "*.bin diff=scope-eval-textconv\n")
    write(root, "inline/pyproject.toml", "[project]\n")
    write(root, "assets/sample.bin", "before\x00data\n")
    write(root, "src/format_only.py", "answer=42\n")
    write(
        root,
        "src/bulk_change.py",
        "".join("old_%03d = %d\n" % (index, index) for index in range(45)),
    )
    write(
        root,
        ".github/workflows/ci.yml",
        "name: CI\n"
        "on: [push]\n"
        "jobs:\n"
        "  test:\n"
        "    runs-on: ubuntu-latest\n",
    )
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    subprocess.run(["git", "commit", "-qm", "baseline"], cwd=root, check=True)

    write(
        root,
        "src/parser.py",
        "def parse_payload(payload):\n"
        "    if payload is None:\n"
        "        return None\n"
        "    return payload[\"value\"]\n",
    )
    write(
        root,
        "src/public_api.py",
        "def fetch_record(record):\n"
        "    return record\n"
        "\n"
        "def _coerce_record(record):\n"
        "    return record\n",
    )
    write(root, "requirements.txt", "click==8.1.7\nhttpx==0.27.0\n")
    write(
        root,
        "package.json",
        "{\n"
        "  \"dependencies\": {\n"
        "    \"chalk\": \"5.3.0\",\n"
        "    \"ora\": \"8.0.1\"\n"
        "  }\n"
        "}\n",
    )
    write(
        root,
        "pyproject.toml",
        "[project]\n"
        "dependencies = [\n"
        "  \"click==8.1.7\",\n"
        "  \"httpx[http2]==0.27.0\",\n"
        "  \"rich==13.7.1\",\n"
        "]\n",
    )
    for path, content in LONG_MANIFESTS.items():
        write(root, path, content(changed=True))
    write(root, "assets/sample.bin", "after\x00data\n")
    write(
        root,
        "inline/pyproject.toml",
        "[project]\n"
        "dependencies = [\n"
        "  \"httpx[http2]==0.27.0\", # an extras bracket ] is not an array closer\n"
        "  'rich==13.7.1']\n"
        "classifiers = [\n"
        "  \"Programming Language :: Python :: 3\",\n"
        "]\n",
    )
    marker = os.path.join(root, "textconv-ran")
    helper = os.path.join(root, "textconv.py")
    write(
        root,
        "textconv.py",
        "import pathlib\n"
        "import sys\n"
        "pathlib.Path(sys.argv[1]).write_text('ran', encoding='utf-8')\n"
        "print(pathlib.Path(sys.argv[2]).read_bytes().hex())\n",
    )
    subprocess.run(
        [
            "git",
            "config",
            "diff.scope-eval-textconv.textconv",
            "%s %s %s" % (sys.executable, helper, marker),
        ],
        cwd=root,
        check=True,
    )
    write(root, "src/format_only.py", "answer = 42\n")
    write(
        root,
        "src/bulk_change.py",
        "".join("new_%03d = %d\n" % (index, index) for index in range(45)),
    )
    write(
        root,
        ".github/workflows/ci.yml",
        "name: CI\n"
        "on: [push, pull_request]\n"
        "jobs:\n"
        "  test:\n"
        "    runs-on: ubuntu-latest\n",
    )


def write_all(root, files):
    for path, content in files.items():
        if content is None:
            os.remove(os.path.join(root, path))
        else:
            write(root, path, content)


# Runs the script as on Python 3.10 and older, where tomllib does not exist.
WITHOUT_TOMLLIB = (
    "import runpy, sys; sys.modules['tomllib'] = None; del sys.argv[0]; "
    "runpy.run_path(sys.argv[0], run_name='__main__')"
)


def report_change(before, after, mode, subdirectory="", interpreter=()):
    """Commit `before`, change the files to `after` and return the script's report."""
    root = tempfile.mkdtemp(prefix="scope-creep-change-")
    git = ["git", "-C", root, "-c", "user.name=scope eval", "-c", "user.email=scope-eval@example.com"]
    try:
        subprocess.run([*git, "init", "-q"], check=True)
        write_all(root, before)
        subprocess.run([*git, "add", "-A"], check=True)
        subprocess.run([*git, "commit", "-qm", "before"], check=True)
        subprocess.run([*git, "tag", "before"], check=True)
        write_all(root, after)
        if mode != "worktree":
            subprocess.run([*git, "add", "-A"], check=True)
        if mode == "base":
            subprocess.run([*git, "commit", "-qm", "after"], check=True)
        options = {"worktree": [], "staged": ["--staged"], "base": ["--base", "before"]}[mode]
        command = [sys.executable, *interpreter, SCRIPT, "--repo", os.path.join(root, subdirectory), *options]
        result = subprocess.run(
            [*command, "--intent", "parser", "--json"], capture_output=True, text=True, check=True
        )
        return json.loads(result.stdout)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def check_manifest_changes():
    print("manifest changes:")
    package = {changed: long_package_json(2, changed) for changed in (False, True)}

    def found(before, after, mode="staged", subdirectory="", interpreter=()):
        report = report_change(before, after, mode, subdirectory, interpreter)
        return [(item["path"], item["name"], item["line"]) for item in report["new_deps"]]

    kleur = ("package.json", "kleur", '"kleur": "^1.0.0",')
    for mode in ("worktree", "staged", "base"):
        before = {"package.json": package[False], "web/index.js": "run()\n"}
        deps = found(before, {"package.json": package[True]}, mode, subdirectory="web")
        check("dependency is detected from a subdirectory, %s" % mode, deps == [kleur], deps)

    report = report_change({"package.json": package[False]}, {"package.json": package[True]}, "staged")
    changed = [item for item in report["likely_creep"] if item["path"] == "package.json"]
    check(
        "whole files are only used for dependencies",
        report["stats"]["additions"] == 2 and [item["signals"] for item in changed] == [["new_dependency"]],
        report["stats"],
    )

    deps = found(
        {"package.json": '{\n  "dependencies": {\n    "a": "1"\n  }\n}\n'},
        {"package.json": '{\n  "dependencies": {\n    "a": "1",\n    "b": "2"\n  },\n  "license": "MIT"\n}\n'},
    )
    check("dependency before a new top-level key is detected", [dep[1] for dep in deps] == ["b"], deps)

    deps = found({"package.json.tmpl": package[False]}, {"package.json.tmpl": None, "package.json": package[False]})
    check("renaming a file to a manifest adds no dependencies", deps == [], deps)

    for mode in ("staged", "base"):
        deps = found(
            {"package.json.tmpl": package[False]},
            {"package.json.tmpl": None, "package.json": package[True]},
            mode,
        )
        check("renaming a file to a manifest while adding a dependency detects it, %s" % mode, deps == [kleur], deps)

    deps = found(
        {"package.json": '{\n  "scripts": {\n    "a": "1"\n  },\n  "dependencies": {\n    "a": "1"\n  }\n}\n'},
        {
            "package.json": '{\n  "scripts": {\n    "a": "1",\n    "k": "run"\n  },\n'
            '  "dependencies": {\n    "a": "1",\n    "k": "^2"\n  }\n}\n'
        },
    )
    check("a script with the same name is not the evidence", deps == [("package.json", "k", '"k": "^2"')], deps)

    deps = found(
        {
            "package.json": '{\n  "scripts": {\n    "a": "1"\n  },\n'
            '  "dependencies": {\n    "scope-creep-probe": "1"\n  }\n}\n'
        },
        {
            "package.json": '{\n  "scripts": {\n    "a": "1",\n    "k": "run"\n  },\n'
            '  "dependencies": {\n    "scope-creep-probe": "1",\n    "k": "^2"\n  }\n}\n'
        },
    )
    check(
        "probe name collision does not pick a script as evidence",
        deps == [("package.json", "k", '"k": "^2"')],
        deps,
    )

    deps = found({"package.json": "{}\n"}, {"package.json": '{"scripts": {"e": "run"}, "dependencies": {"e": "^2"}}\n'})
    expected = [("package.json", "e", '{"scripts": {"e": "run"}, "dependencies": {"e": "^2"}}')]
    check("a dependency in a one-line manifest has its line", deps == expected, deps)

    deps = found(
        {"package.json": "{}\n"},
        {"package.json": json.dumps({key: {"react": "^19"} for key in ("devDependencies", "peerDependencies")}, indent=2)},
    )
    check("a dependency in two sections has its line", deps == [("package.json", "react", '"react": "^19"')], deps)

    deps = found(
        {"package.json": package[False], "pyproject.toml": "[project]\ndependencies = [\n]\n"},
        {"package.json": package[True], "pyproject.toml": '[project]\ndependencies = [\n  "click>=8",\n]\n'},
        interpreter=("-c", WITHOUT_TOMLLIB),
    )
    check(
        "without tomllib package.json is parsed and pyproject.toml is read by line",
        deps == [kleur, ("pyproject.toml", "click", '"click>=8",')],
        deps,
    )

    if tomllib:
        check_pyproject_changes(found)
    else:
        print("  SKIP pyproject.toml checks, they need Python 3.11")

    deps = found({"package.json": package[False]}, {"package.json": package[True] + "broken\n"})
    check("a manifest that cannot be parsed does not stop the report", deps == [], deps)


def check_pyproject_changes(found):
    lists = '[project]\ndependencies = ["click>=8"]\nclassifiers = [\n%s]\n'
    names = ["Topic :: %s" % name for name in "ABCDEF"]
    deps = found(
        {"pyproject.toml": lists % "".join('  "%s",\n' % name for name in names)},
        {"pyproject.toml": lists % "".join('  "%s",\n' % name for name in names + ["Typing :: Typed"])},
    )
    check("a list after one-line dependencies is not read as dependencies", deps == [], deps)

    deps = found(
        {"pyproject.toml": long_poetry(False)},
        {"pyproject.toml": long_poetry(False) + '\n[[tool.poetry.source]]\nname = "mirror"\n'},
    )
    check("a Poetry source is not a dependency", deps == [], deps)

    deps = found(
        {"pyproject.toml": "[project]\ndependencies = [\n]\n"},
        {"pyproject.toml": '[project]\nkeywords = ["click"]\ndependencies = [\n  "clickhouse",\n  "click",\n]\n'},
    )
    expected = [("pyproject.toml", "click", '"click",'), ("pyproject.toml", "clickhouse", '"clickhouse",')]
    check("a keyword or a longer name is not the evidence", deps == expected, deps)

    poetry = "[tool.poetry.dependencies]\n"
    for line in ('click = "^8"', 'click.version = "^8"', "[tool.poetry.dependencies.click]"):
        added = 'clickhouse = "1"\n%s\n' % line + 'version = "^8"\n' * line.startswith("[")
        deps = found({"pyproject.toml": poetry}, {"pyproject.toml": poetry + added})
        expected = [("pyproject.toml", "click", line), ("pyproject.toml", "clickhouse", 'clickhouse = "1"')]
        check("Poetry dependency has its line: %s" % line, deps == expected, deps)

    deps = found(
        {"pyproject.toml": '[project]\nname = "app"\n'},
        {"pyproject.toml": '[project]\nname = "app"\ndependencies = ["dependencies>=1", "pen"]\n'},
    )
    line = 'dependencies = ["dependencies>=1", "pen"]'
    expected = [("pyproject.toml", name, line) for name in ("dependencies", "pen")]
    check("a name that is also in the key has its line", deps == expected, deps)


def check_api_renames():
    print("API renames:")

    def found(before, after):
        report = report_change({"src/api.py": before}, {"src/api.py": after}, "staged")
        return [(item["kind"], item["from"], item["to"]) for item in report["api_renames"]]

    renames = found(
        "def parse(text):\n    return text\n",
        "def parse(text, strict=False):\n    return text\n\ndef validate(text):\n    return bool(text)\n",
    )
    check("a changed signature next to a new function is not a rename", renames == [], renames)

    renames = found(
        "def parse(text):\n    return text\n\ndef load(path):\n    return path\n",
        "def parse(text, strict=False):\n    return text\n\ndef read(path):\n    return path\n",
    )
    check("a rename next to a changed signature is detected", renames == [("function", "load", "read")], renames)

    renames = found("def foo(): pass\n", "def bar(): pass\nclass foo: pass\n")
    check("a new class with the old function name does not hide a rename", renames == [("function", "foo", "bar")], renames)

    renames = found(
        "class A:\n    def foo(self): pass\nclass B:\n    def foo(self): pass\n",
        "class A:\n    def foo(self, x): pass\nclass B:\n    def bar(self): pass\n",
    )
    check("a method renamed in one of two classes is detected", renames == [("function", "foo", "bar")], renames)


def check_quoted_paths():
    print("paths that git quotes:")
    before = {"café/package.json": long_package_json(2, False), "docs/it's.md": "one\n"}
    after = {
        "café/package.json": long_package_json(2, True),
        "docs/it's.md": "two\n",
        "docs/日本語.md": "one\n",
        "docs/empty-é.md": "",  # only the "diff --git" line names an empty file
    }
    report = report_change(before, after, "staged")
    paths = sorted(item["path"] for item in report["likely_creep"])
    check("paths are reported as they are on disk", paths == sorted(after), paths)
    deps = [(item["path"], item["name"]) for item in report["new_deps"]]
    check("dependency is detected in a non-ASCII folder", deps == [("café/package.json", "kleur")], deps)

    for name, header in [
        ("café.py", r'"a/caf\303\251.py" "b/caf\303\251.py"'),
        ('say "hi".py', r'"a/say \"hi\".py" "b/say \"hi\".py"'),
        ("back\\303.py", r'"a/back\\303.py" "b/back\\303.py"'),
        # With core.quotePath=false, git leaves non-ASCII characters as they are.
        ('日 "é".py', r'"a/日 \"é\".py" "b/日 \"é\".py"'),
        ("Screenshot\u202fPM.png", "a/Screenshot\u202fPM.png b/Screenshot\u202fPM.png"),
    ]:
        diff = "diff --git %s\nold mode 100644\nnew mode 100755\n" % header
        result = subprocess.run(
            [sys.executable, SCRIPT, "--diff", "-", "--intent", "parser"],
            input=diff.encode("utf-8"),
            capture_output=True,
            env={**os.environ, "PYTHONIOENCODING": "cp1252"},  # as when piped on Windows
        )
        shown = result.stdout.decode("utf-8", "replace").splitlines()[-1:]
        expected = ["  SPLIT OR JUSTIFY: %s (no intent/path keyword overlap)" % name]
        check("piped diff shows %r" % name, shown == expected, shown or result.stderr.decode()[-200:])


def main():
    root = tempfile.mkdtemp(prefix="scope-creep-eval-")
    try:
        build_repo(root)
        marker = os.path.join(root, "textconv-ran")
        result = subprocess.run(
            [
                sys.executable,
                SCRIPT,
                "--repo",
                root,
                "--intent",
                "fix null dereference in parser",
                "--json",
            ],
            capture_output=True,
            text=True,
        )

        print("scope classification:")
        check("script exits successfully", result.returncode == 0, result.stderr.strip())
        try:
            report = json.loads(result.stdout)
        except json.JSONDecodeError as error:
            report = {}
            check("stdout is valid JSON", False, str(error))
        else:
            check("stdout is valid JSON", True)

        in_scope = {item["path"] for item in report.get("in_scope", [])}
        creep = {item["path"] for item in report.get("likely_creep", [])}
        deps = report.get("new_deps", [])
        renames = report.get("api_renames", [])
        config = {item["path"] for item in report.get("config_edits", [])}
        stats = report.get("stats", {})

        check("parser fix is in scope", "src/parser.py" in in_scope, sorted(in_scope))
        check("CI edit is likely creep", ".github/workflows/ci.yml" in creep, sorted(creep))
        check("CI edit is classified as config", ".github/workflows/ci.yml" in config, sorted(config))
        check(
            "new dependency is detected",
            any(item.get("name") == "httpx" and item.get("path") == "requirements.txt" for item in deps),
            deps,
        )
        check(
            "package.json dependency is detected",
            any(item.get("name") == "ora" and item.get("path") == "package.json" for item in deps),
            deps,
        )
        check(
            "pyproject dependency with extras is detected",
            any(item.get("name") == "httpx" and item.get("path") == "pyproject.toml" for item in deps),
            deps,
        )
        check(
            "pyproject dependency is detected",
            any(item.get("name") == "rich" and item.get("path") == "pyproject.toml" for item in deps),
            deps,
        )
        check("git textconv command is not executed", not os.path.exists(marker), marker)
        inline_deps = {item.get("name") for item in deps if item.get("path") == "inline/pyproject.toml"}
        check("extras and comments do not close the inline fixture list", "httpx" in inline_deps, inline_deps)
        check("dependency on the inline closing line is detected", "rich" in inline_deps, inline_deps)
        check("classifiers after an inline closer are not dependencies", inline_deps == {"httpx", "rich"}, inline_deps)
        for path in LONG_MANIFESTS:
            if path.endswith(".toml") and not tomllib:
                continue
            long_deps = [item.get("name") for item in deps if item.get("path") == path]
            check("dependency far below its heading is detected in %s" % path, long_deps == ["kleur"], long_deps)
        long_churn = {
            item["path"]: (item["additions"], item["deletions"])
            for item in report.get("likely_creep", [])
            if item["path"] in LONG_MANIFESTS
        }
        check(
            "reading whole manifests does not change the churn",
            long_churn == {path: (2, 0) for path in LONG_MANIFESTS},
            long_churn,
        )
        check("dependency file is likely creep", "requirements.txt" in creep, sorted(creep))
        check(
            "public API rename is detected",
            any(
                item.get("path") == "src/public_api.py"
                and item.get("from") == "load_record"
                and item.get("to") == "fetch_record"
                for item in renames
            ),
            renames,
        )
        check(
            "private helper rename is ignored",
            not any(item.get("from", "").startswith("_") for item in renames),
            renames,
        )
        check(
            "formatting-only file is detected",
            "src/format_only.py" in stats.get("formatting_only_files", []),
            stats.get("formatting_only_files", []),
        )
        check(
            "oversized hunk is detected",
            any(item.get("path") == "src/bulk_change.py" for item in stats.get("oversized_hunks", [])),
            stats.get("oversized_hunks", []),
        )

        print()
        check_git_settings(root)

        print()
        plain_diff = os.path.join(root, "plain.diff")
        write(
            root,
            "plain.diff",
            "--- a/src/parser.py\n"
            "+++ b/src/parser.py\n"
            "@@ -1 +1,2 @@\n"
            " def parse_payload(payload):\n"
            "+    return payload\n",
        )
        plain_result = subprocess.run(
            [
                sys.executable,
                SCRIPT,
                "--diff",
                plain_diff,
                "--intent",
                "parser change",
                "--json",
            ],
            capture_output=True,
            text=True,
        )
        try:
            plain_report = json.loads(plain_result.stdout)
        except json.JSONDecodeError:
            plain_report = {}
        check(
            "plain unified diff without git headers is parsed",
            plain_result.returncode == 0
            and plain_report.get("stats", {}).get("files_touched") == 1
            and plain_report.get("in_scope", [{}])[0].get("path") == "src/parser.py",
            plain_result.stderr.strip() or plain_result.stdout.strip(),
        )

        print()
        check_manifest_changes()

        print()
        check_api_renames()

        print()
        check_quoted_paths()

        print()
        if all(checks):
            print("PASS: %d/%d checks" % (len(checks), len(checks)))
            return 0
        print("FAIL: %d/%d checks passed" % (sum(checks), len(checks)))
        return 1
    finally:
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
