#!/usr/bin/env python3
"""
Classify scope signals in a unified diff.

Usage:
    python3 scope_creep.py --repo . --intent "fix parser crash" --json
    python3 scope_creep.py --repo . --staged --json
    python3 scope_creep.py --repo . --base main --json
    python3 scope_creep.py --diff change.diff --intent "fix parser crash" --json

Python stdlib only. Python 3.11 or newer is needed to parse pyproject.toml; older
versions check its changed lines instead. Runs locally and never changes the target repository.
"""

import argparse
import collections
import json
import os
import re
import subprocess
import sys

try:
    import tomllib
except ImportError:  # Python 3.10 and older
    tomllib = None


DEFAULT_HUNK_THRESHOLD = 80
STOP_WORDS = {
    "add", "branch", "bug", "change", "changes", "chore", "develop",
    "development", "feat", "feature", "fix", "fixed", "main", "master",
    "the", "this", "to", "update", "with",
}
WHOLE_FILE_CONTEXT = 1_000_000
PROBE_NAME = "scope-creep-probe"
CONFIG_EXTENSIONS = {".toml", ".yaml", ".yml"}
BUILD_FILES = {
    "cmakelists.txt", "docker-compose.yaml", "docker-compose.yml",
    "dockerfile", "makefile", "meson.build", "procfile",
}
SYMBOL_RE = re.compile(
    r"^\s*(?:(?:async\s+)?def\s+([A-Za-z_]\w*)|class\s+([A-Za-z_]\w*))"
)
HUNK_RE = re.compile(
    r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(.*)$"
)
HEADER_PATH_RE = re.compile(r'"(?:\\.|[^"\\])*"|\S+', re.ASCII)
# A diff ends its lines with a line feed. str.splitlines() also cuts at \f, \v, U+0085, U+2028 and others,
# which a path that git did not quote and a changed line may hold.
LINE_END_RE = re.compile(r"\r\n|\r|\n")
REQUIREMENTS_RE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9_.-]*)")
JSON_PROPERTY_RE = re.compile(r'^\s*"([A-Za-z0-9@/_.-]+)"\s*:\s*(.+?)[,]?\s*$')
PYPROJECT_STRING_RE = re.compile(r'^\s*["\']([A-Za-z0-9][A-Za-z0-9_.-]*)[^"\']*["\']\s*,?\s*(?:\]\s*)?(?:#.*)?$')
PYPROJECT_ASSIGN_RE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9_.-]*)\s*=\s*(.+)$")


def clean_path(value):
    """Normalize a git header path without touching the filesystem."""
    value = value.strip()
    if "\t" in value:
        value = value.split("\t", 1)[0].rstrip()
    if value.startswith('"') and value.endswith('"'):
        try:
            # git writes a non-ASCII name as the octal bytes of its UTF-8 form: "caf\303\251"
            value = value[1:-1].encode().decode("unicode_escape").encode("latin-1").decode()
        except UnicodeError:
            value = value[1:-1]
    if value in {"/dev/null", "dev/null"}:
        return None
    if value.startswith(("a/", "b/")):
        value = value[2:]
    return value


def header_paths(rest):
    """The two paths of a "diff --git" line.

    Git quotes a path with a quote, a backslash or a control character in it and, unless
    core.quotePath is off, one with a non-ASCII character. It does not quote a path with a
    space: `a/my file.txt b/my file.txt`. Where nothing was renamed, both halves are the
    same path, so the line is cut in its middle. A rename has its own lines.
    """
    parts = HEADER_PATH_RE.findall(rest)
    if len(parts) > 2 and '"' not in rest and len(rest) % 2 and rest[len(rest) // 2] == " ":
        old, new = rest[:len(rest) // 2], rest[len(rest) // 2 + 1:]
        if old == new or old.split("/", 1)[1:] == new.split("/", 1)[1:] != []:
            return clean_path(old), clean_path(new)
    return [clean_path(part) for part in parts[:2]] + [None] * (2 - len(parts[:2]))


def new_file(old_path=None, new_path=None):
    return {
        "old_path": old_path,
        "new_path": new_path,
        "path": new_path or old_path or "unknown",
        "hunks": [],
    }


def parse_diff(text):
    """Parse the file and hunk structure needed by the classifiers."""
    files = []
    current = None
    hunk = None
    old_remaining = new_remaining = 0

    for raw in LINE_END_RE.split(text):
        if raw.startswith("diff --git "):
            current = new_file(*header_paths(raw[len("diff --git "):]))
            files.append(current)
            hunk = None
            continue

        if current is None:
            if not raw.startswith("--- "):
                continue
            current = new_file()
            files.append(current)

        match = HUNK_RE.match(raw)
        if match:
            old_remaining = int(match.group(2) or "1")
            new_remaining = int(match.group(4) or "1")
            hunk = {"header": raw, "lines": []}
            current["hunks"].append(hunk)
            continue

        if hunk is not None:
            if not raw:
                continue
            marker = raw[0]
            if marker not in {" ", "+", "-"}:
                continue
            entry = {
                "marker": marker,
                "text": raw[1:],
                "index": len(hunk["lines"]),
            }
            hunk["lines"].append(entry)
            if marker != "+":
                old_remaining -= 1
            if marker != "-":
                new_remaining -= 1
            if old_remaining <= 0 and new_remaining <= 0:
                hunk = None
            continue

        if raw.startswith("--- ") and current["hunks"]:
            current = new_file()
            files.append(current)
        if raw.startswith("rename from "):
            current["old_path"] = clean_path(raw[len("rename from "):])
            current["path"] = current["new_path"] or current["old_path"]
            continue
        if raw.startswith("rename to "):
            current["new_path"] = clean_path(raw[len("rename to "):])
            current["path"] = current["new_path"] or current["old_path"]
            continue
        if raw.startswith("--- "):
            current["old_path"] = clean_path(raw[4:])
            current["path"] = current["new_path"] or current["old_path"] or "unknown"
            continue
        if raw.startswith("+++ "):
            current["new_path"] = clean_path(raw[4:])
            current["path"] = current["new_path"] or current["old_path"] or "unknown"
            continue

    return files


def changed_lines(file_change, marker):
    return [
        entry["text"]
        for hunk in file_change["hunks"]
        for entry in hunk["lines"]
        if entry["marker"] == marker
    ]


def tokenize(value):
    value = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", value)
    value = re.sub(r"[^A-Za-z0-9]+", " ", value).lower()
    return {
        token for token in value.split()
        if len(token) >= 3 and token not in STOP_WORDS
    }


def subsystem(path):
    parts = path.split("/")
    return parts[0] if len(parts) > 1 else "(root)"


def config_kind(path):
    normalized = path.lower()
    name = os.path.basename(normalized)
    extension = os.path.splitext(name)[1]
    if normalized.startswith(".github/"):
        return "ci"
    if name in BUILD_FILES or name.startswith("dockerfile."):
        return "build"
    if extension in CONFIG_EXTENSIONS:
        return "config"
    return None


def requirement_dependency(line):
    stripped = line.strip()
    if not stripped or stripped.startswith(("#", "-", ".")):
        return None
    match = REQUIREMENTS_RE.match(stripped)
    if not match:
        return None
    return match.group(1).lower().replace("_", "-"), stripped


def package_json_dependencies(file_change, marker):
    dependencies = []
    for hunk in file_change["hunks"]:
        in_dependencies = False
        for entry in hunk["lines"]:
            line = entry["text"]
            top_key = re.match(r'^\s{0,2}"([^"]+)"\s*:', line)
            if top_key:
                in_dependencies = top_key.group(1) in {
                    "dependencies", "devDependencies", "optionalDependencies",
                    "peerDependencies",
                }
                continue
            if entry["marker"] != marker or not in_dependencies:
                continue
            match = JSON_PROPERTY_RE.match(line)
            if match:
                dependencies.append((match.group(1).lower(), line.strip()))
    return dependencies


def pyproject_dependencies(file_change, marker):
    dependencies = []
    section = None
    in_project_list = False
    for hunk in file_change["hunks"]:
        for entry in hunk["lines"]:
            line = entry["text"]
            section_match = re.match(r"^\s*\[([^]]+)\]\s*$", line)
            if section_match:
                section = section_match.group(1).lower()
                in_project_list = False
                continue
            if section == "project" and re.match(r"^\s*dependencies\s*=\s*\[", line):
                in_project_list = True
                continue
            project_dependency_line = in_project_list
            unquoted_line = re.sub(r'"(?:\\.|[^"\\])*"|\'[^\']*\'', "", line).split("#", 1)[0]
            if in_project_list and "]" in unquoted_line:
                in_project_list = False
            if entry["marker"] != marker:
                continue
            if project_dependency_line:
                match = PYPROJECT_STRING_RE.match(line)
                if match:
                    dependencies.append((match.group(1).lower().replace("_", "-"), line.strip()))
            elif section in {"tool.poetry.dependencies", "tool.poetry.group.dev.dependencies"}:
                match = PYPROJECT_ASSIGN_RE.match(line)
                if match and match.group(1).lower() != "python":
                    dependencies.append((match.group(1).lower().replace("_", "-"), line.strip()))
    return dependencies


def dependency_lines(file_change, marker):
    path = file_change["path"].lower()
    name = os.path.basename(path)
    if name.startswith("requirements") and name.endswith(".txt"):
        found = []
        for line in changed_lines(file_change, marker):
            parsed = requirement_dependency(line)
            if parsed:
                found.append(parsed)
        return found
    if name == "package.json":
        return package_json_dependencies(file_change, marker)
    if name == "pyproject.toml":
        return pyproject_dependencies(file_change, marker)
    return []


def table(data, *keys):
    """Return a nested table of parsed JSON or TOML, or an empty one."""
    for key in keys:
        data = data.get(key) if isinstance(data, dict) else None
    return data if isinstance(data, dict) else {}


def declared_in_package_json(text):
    """Map each normalized dependency name to the name as it is written."""
    data = json.loads(text) if text else {}
    return {
        name.lower(): name
        for section in (
            "dependencies", "devDependencies", "optionalDependencies", "peerDependencies",
        )
        for name in table(data, section)
    }


def declared_in_pyproject(text):
    """Map each normalized dependency name to the name as it is written."""
    data = tomllib.loads(text)
    requirements = table(data, "project").get("dependencies")
    names = [item for item in requirements if isinstance(item, str)] if isinstance(requirements, list) else []
    for section in (("dependencies",), ("group", "dev", "dependencies")):
        names.extend(name for name in table(data, "tool", "poetry", *section) if name.lower() != "python")
    matches = [REQUIREMENTS_RE.match(name) for name in names]
    return {match.group(1).lower().replace("_", "-"): match.group(1) for match in matches if match}


# A manifest without a reader is checked line by line, see dependency_lines().
MANIFEST_READERS = {"package.json": declared_in_package_json}
if tomllib:
    MANIFEST_READERS["pyproject.toml"] = declared_in_pyproject


def file_version(file_change, marker):
    """List the lines of the old ("-") or new ("+") file of a whole-file diff."""
    return [
        entry["text"]
        for hunk in file_change["hunks"]
        for entry in hunk["lines"]
        if entry["marker"] in {" ", marker}
    ]


def unique_probe_name(existing):
    """Pick a valid package name not already declared in the manifest."""
    probe = PROBE_NAME
    suffix = 1
    while probe in existing:
        probe = "%s-%d" % (PROBE_NAME, suffix)
        suffix += 1
    return probe


def declaring_line(lines, written_name, declared, probe=PROBE_NAME):
    """Find the line that declares a dependency.

    The same name can be in other places, such as a script or a list of keywords.
    So rename it in one place at a time and parse the file again: only where it
    is declared does the new name become a dependency.
    """
    whole_name = re.compile(r"(?<![\w@/-])%s(?![\w@/-])" % re.escape(written_name))
    for index, line in enumerate(lines):
        for match in whole_name.finditer(line):
            renamed = line[:match.start()] + probe + line[match.end():]
            try:
                if probe in declared("\n".join([*lines[:index], renamed, *lines[index + 1:]])):
                    return line.strip()
            except (ValueError, RecursionError):
                continue
    return written_name


def new_manifest_dependencies(manifest):
    """Compare the parsed old and new file. Return None if one cannot be parsed."""
    declared = MANIFEST_READERS[os.path.basename(manifest["path"]).lower()]
    old_lines, new_lines = (file_version(manifest, marker) for marker in "-+")
    try:
        old, new = declared("\n".join(old_lines)), declared("\n".join(new_lines))
    except (ValueError, RecursionError):
        return None
    probe = unique_probe_name(new)
    return [
        (name, declaring_line(new_lines, written_name, declared, probe))
        for name, written_name in new.items()
        if name not in old
    ]


def find_new_dependencies(files, manifests=()):
    """List added dependencies, from the whole-file diff of a manifest if there is one."""
    whole_files = {(item["old_path"], item["path"]): item for item in manifests}
    found = []
    for file_change in files:
        manifest = whole_files.get((file_change["old_path"], file_change["path"]))
        dependencies = new_manifest_dependencies(manifest) if manifest else None
        if dependencies is None:
            removed = {name for name, _line in dependency_lines(file_change, "-")}
            dependencies = [
                (name, line)
                for name, line in dependency_lines(file_change, "+")
                if name not in removed
            ]
        found.extend(
            {"path": file_change["path"], "name": name, "line": line}
            for name, line in dependencies
        )
    unique = {(item["path"], item["name"]): item for item in found}
    return [unique[key] for key in sorted(unique)]


def declaration(entry):
    match = SYMBOL_RE.match(entry["text"])
    if not match:
        return None
    name = match.group(1) or match.group(2)
    if name.startswith("_"):
        return None
    kind = "function" if match.group(1) else "class"
    return {"kind": kind, "name": name, "entry": entry}


def without_kept_names(removed, added):
    """Drop each declaration that has the same kind and name on both sides.

    Only its signature changed. They are paired one to one, nearest first, because
    several classes in a hunk can have a method of the same name.
    """
    pairs = sorted(
        (abs(old["entry"]["index"] - new["entry"]["index"]), old_index, new_index)
        for old_index, old in enumerate(removed)
        for new_index, new in enumerate(added)
        if (old["kind"], old["name"]) == (new["kind"], new["name"])
    )
    kept_old, kept_new = set(), set()
    for _distance, old_index, new_index in pairs:
        if old_index not in kept_old and new_index not in kept_new:
            kept_old.add(old_index)
            kept_new.add(new_index)
    return (
        [item for index, item in enumerate(removed) if index not in kept_old],
        [item for index, item in enumerate(added) if index not in kept_new],
    )


def find_api_renames(files):
    renames = []
    for file_change in files:
        for hunk in file_change["hunks"]:
            removed = [declaration(e) for e in hunk["lines"] if e["marker"] == "-"]
            added = [declaration(e) for e in hunk["lines"] if e["marker"] == "+"]
            removed = [item for item in removed if item]
            added = [item for item in added if item]
            removed, added = without_kept_names(removed, added)
            used = set()
            for old in removed:
                candidates = [
                    (abs(old["entry"]["index"] - new["entry"]["index"]), index, new)
                    for index, new in enumerate(added)
                    if index not in used
                    and new["kind"] == old["kind"]
                    and new["name"] != old["name"]
                ]
                if not candidates:
                    continue
                distance, index, new = min(candidates)
                if distance > 12:
                    continue
                used.add(index)
                renames.append({
                    "path": file_change["path"],
                    "kind": old["kind"],
                    "from": old["name"],
                    "to": new["name"],
                    "hunk": hunk["header"],
                })
    return sorted(renames, key=lambda item: (item["path"], item["from"], item["to"]))


def lines_are_formatting_only(removed, added):
    if not removed or len(removed) != len(added):
        return False
    normalize = lambda line: re.sub(r"\s+", "", line)
    return [normalize(line) for line in removed] == [normalize(line) for line in added]


def classify(files, intent, hunk_threshold, manifests=()):
    intent_words = tokenize(intent)
    new_deps = find_new_dependencies(files, manifests)
    api_renames = find_api_renames(files)
    dep_paths = {item["path"] for item in new_deps}
    rename_paths = {item["path"] for item in api_renames}

    config_edits = []
    oversized = []
    formatting_only = []
    subsystems = collections.Counter()
    additions = deletions = 0
    file_metrics = {}

    for file_change in files:
        path = file_change["path"]
        subsystems[subsystem(path)] += 1
        added_lines = changed_lines(file_change, "+")
        removed_lines = changed_lines(file_change, "-")
        file_additions = len(added_lines)
        file_deletions = len(removed_lines)
        file_metrics[id(file_change)] = (file_additions, file_deletions)
        additions += file_additions
        deletions += file_deletions
        kind = config_kind(path)
        if kind:
            config_edits.append({
                "path": path,
                "kind": kind,
                "churn": file_additions + file_deletions,
            })
        if lines_are_formatting_only(removed_lines, added_lines):
            formatting_only.append(path)
        for hunk in file_change["hunks"]:
            churn = sum(1 for entry in hunk["lines"] if entry["marker"] in {"+", "-"})
            if churn > hunk_threshold:
                oversized.append({"path": path, "hunk": hunk["header"], "churn": churn})

    config_paths = {item["path"] for item in config_edits}
    oversized_paths = {item["path"] for item in oversized}
    formatting_paths = set(formatting_only)
    in_scope = []
    likely_creep = []

    for file_change in sorted(files, key=lambda item: item["path"]):
        path = file_change["path"]
        overlap = sorted(intent_words & tokenize(path))
        score = round(len(overlap) / max(1, len(intent_words)), 3)
        signals = []
        if path in dep_paths:
            signals.append("new_dependency")
        if path in rename_paths:
            signals.append("public_api_rename")
        if path in config_paths:
            signals.append("config_edit")
        if path in oversized_paths:
            signals.append("oversized_hunk")
        if path in formatting_paths:
            signals.append("formatting_only")

        additions_for_file, deletions_for_file = file_metrics[id(file_change)]
        reasons = []
        if overlap:
            reasons.append("intent/path overlap: %s" % ", ".join(overlap))
        elif intent_words:
            reasons.append("no intent/path keyword overlap")
        else:
            reasons.append("intent has no usable keywords")
        reasons.extend(signal.replace("_", " ") for signal in signals)
        item = {
            "path": path,
            "subsystem": subsystem(path),
            "relatedness": score,
            "overlap": overlap,
            "signals": signals,
            "reasons": reasons,
            "additions": additions_for_file,
            "deletions": deletions_for_file,
        }
        (in_scope if overlap else likely_creep).append(item)

    return {
        "intent": intent,
        "in_scope": in_scope,
        "likely_creep": likely_creep,
        "new_deps": new_deps,
        "api_renames": api_renames,
        "config_edits": sorted(config_edits, key=lambda item: item["path"]),
        "stats": {
            "files_touched": len(files),
            "additions": additions,
            "deletions": deletions,
            "subsystems": dict(sorted(subsystems.items())),
            "oversized_hunks": oversized,
            "formatting_only_files": sorted(formatting_only),
            "hunk_threshold": hunk_threshold,
        },
    }


# parse_diff() reads the default form of a diff. Many people set diff.mnemonicPrefix (paths start
# with i/ and w/), colors that stay on in a pipe, or diff.submodule=log (no diff of a submodule).
GIT_DEFAULTS = [
    part
    for setting in (
        "diff.mnemonicPrefix=false", "diff.noprefix=false", "diff.srcPrefix=a/", "diff.dstPrefix=b/",
        "diff.relative=false", "diff.submodule=short", "color.diff=false",
        # A path is quoted the same way for everyone, copies are not searched for, a submodule that
        # moved is in the diff, and the hunks are cut the same way. These are git's defaults.
        "core.quotePath=true", "diff.renames=true", "diff.ignoreSubmodules=untracked",
        "diff.algorithm=myers", "diff.interHunkContext=0",
    )
    for part in ("-c", setting)
]


def run_git(repo, args):
    result = subprocess.run(
        ["git", *GIT_DEFAULTS, "-C", repo, *args],
        capture_output=True,
        text=True,
        # Decode git output as UTF-8. With text=True and no encoding, Python uses
        # the locale default (cp1252 on Windows), which raises UnicodeDecodeError
        # on non-Latin-1 bytes in diffs or commit messages (emoji, em-dashes, …).
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "git command failed")
    return result.stdout


def diff_command(args, context, pathspecs=()):
    command = ["diff", "--no-ext-diff", "--no-textconv", "--unified=%d" % context]
    if args.staged:
        command.append("--cached")
    elif args.base:
        command.append("%s...HEAD" % args.base)
    return [*command, "--", *pathspecs]


def read_diff(args):
    if args.diff == "-":
        return sys.stdin.buffer.read().decode("utf-8", "replace")
    if args.diff:
        with open(args.diff, encoding="utf-8", errors="replace") as handle:
            return handle.read()
    return run_git(args.repo, diff_command(args, context=3))


def read_manifest_diff(args, files):
    """Read the manifests with all their lines, so both versions can be parsed.

    A saved diff has only the lines it was saved with. Include both old and new
    paths from the parsed diff so git preserves rename detection.
    """
    if args.diff:
        return ""
    paths = sorted({
        path
        for item in files
        if item["new_path"] and os.path.basename(item["new_path"]).lower() in MANIFEST_READERS
        for path in (item["old_path"], item["new_path"])
        if path
    })
    if not paths:
        return ""
    pathspecs = [":(top,literal)%s" % path for path in paths]
    return run_git(args.repo, diff_command(args, WHOLE_FILE_CONTEXT, pathspecs))


def fallback_intent(repo):
    try:
        branch = run_git(repo, ["branch", "--show-current"]).strip()
    except RuntimeError:
        branch = ""
    return branch or "detached HEAD"


def print_human(report):
    stats = report["stats"]
    print("SCOPE REPORT")
    print("intent: %s" % report["intent"])
    print(
        "files: %(files_touched)d  additions: %(additions)d  deletions: %(deletions)d"
        % stats
    )
    print("subsystems: %s" % (", ".join(
        "%s=%d" % item for item in stats["subsystems"].items()
    ) or "none"))
    print("in scope: %d" % len(report["in_scope"]))
    for item in report["in_scope"]:
        print("  KEEP? %s (%s)" % (item["path"], "; ".join(item["reasons"])))
    print("likely creep: %d" % len(report["likely_creep"]))
    for item in report["likely_creep"]:
        print("  SPLIT OR JUSTIFY: %s (%s)" % (item["path"], "; ".join(item["reasons"])))


def build_parser():
    parser = argparse.ArgumentParser(description="Detect scope signals in a git unified diff.")
    parser.add_argument("--repo", default=".", help="Target git repository (default: current directory).")
    parser.add_argument("--diff", help="Read a unified diff from a file, or '-' for stdin.")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--staged", action="store_true", help="Analyze the staged diff.")
    modes.add_argument("--base", help="Analyze BASE...HEAD for a branch diff.")
    parser.add_argument("--intent", help="One-line intent; defaults to the current branch name.")
    parser.add_argument(
        "--hunk-threshold",
        type=int,
        default=DEFAULT_HUNK_THRESHOLD,
        help="Flag hunks with churn above this value (default: 80).",
    )
    parser.add_argument("--json", action="store_true", help="Emit the full JSON report.")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.diff and (args.staged or args.base):
        parser.error("--diff cannot be combined with --staged or --base")
    if args.hunk_threshold < 1:
        parser.error("--hunk-threshold must be at least 1")

    try:
        diff_text = read_diff(args)
        intent = args.intent.strip() if args.intent and args.intent.strip() else fallback_intent(args.repo)
        files = parse_diff(diff_text)
        manifests = parse_diff(read_manifest_diff(args, files))
        report = classify(files, intent, args.hunk_threshold, manifests)
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        print("scope_creep.py: error: %s" % error, file=sys.stderr)
        return 2

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if args.json:
        json.dump(report, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
    else:
        print_human(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
