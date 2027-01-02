#!/usr/bin/env python3
"""Diagnose dependency manifest footguns with an offline-first core.

Supported inputs are requirements.txt, pyproject.toml, and package.json.
The default run reads only the selected file. Passing --online explicitly adds
PyPI lookups for exact Python pins so fully yanked releases can be reported.
"""

# SPDX-License-Identifier: Apache-2.0

import argparse
import codecs
from collections import Counter, defaultdict
from itertools import combinations, zip_longest
import json
from pathlib import Path
import re
import sys


PYTHON_NAME_RE = re.compile(
    r"^([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]+\])?\s*(.*)$"
)
URL_REQUIREMENT_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")
EGG_NAME_RE = re.compile(r"[#&]egg=([A-Za-z0-9][A-Za-z0-9._-]*)")
EXACT_PIN_RE = re.compile(r"(?:^|,)\s*==\s*([^,;\s]+)")
NPM_UNPINNED_RE = re.compile(r"^(?:|\*|latest|[xX](?:\.[xX*]){0,2})$")
PYTHON_MARKER_RE = re.compile(
    r"^python_(full_)?version\s*(==|!=|<=|>=|<|>)\s*['\"](\d+(?:\.\d+){1,2})['\"]$",
    re.IGNORECASE,
)
POETRY_PYTHON_RE = re.compile(
    r"^(==|!=|<=|>=|<|>|\^|~)?\s*(\d+(?:\.\d+){0,2})(?:\.(\*|[xX]))?$"
)

BACKPORTS = {
    "asyncio": "Python 3.4 and newer include asyncio in the standard library.",
    "configparser": "Python 3 includes configparser in the standard library.",
    "dataclasses": "Python 3.7 and newer include dataclasses in the standard library.",
    "enum34": "Python 3.4 and newer include enum in the standard library.",
    "functools32": "Modern Python includes the relevant functools features.",
    "futures": "Python 3.2 and newer include concurrent.futures.",
    "ipaddress": "Python 3.3 and newer include ipaddress in the standard library.",
    "pathlib": "Python 3.4 and newer include pathlib in the standard library.",
    "singledispatch": "Python 3.4 and newer include functools.singledispatch.",
    "subprocess32": "Modern Python includes the maintained subprocess implementation.",
    "typing": "Python 3.5 and newer include typing in the standard library.",
}


def normalize_name(name):
    """Return the normalized package name used for grouping."""
    return re.sub(r"[-_.]+", "-", name).lower()


def new_entry(name, spec, line, ecosystem, marker="", section="", python_constraint=""):
    """Build the internal representation shared by all manifest parsers."""
    return {
        "package": name.lower() if ecosystem == "npm" else normalize_name(name),
        "spec": spec.strip(),
        "line": line,
        "ecosystem": ecosystem,
        "marker": marker.strip(),
        "section": section,
        "python_constraint": python_constraint.strip(),
    }


def parse_python_requirement(value, line, ecosystem="python"):
    """Parse the useful subset of a PEP 508 requirement without packaging."""
    value = re.split(r"\s+#", value, maxsplit=1)[0].strip()
    if not value or value.startswith(("#", "-")):
        return None
    parts = value.split(";", 1)
    requirement = parts[0].strip()
    marker = parts[1].strip() if len(parts) == 2 else ""
    if URL_REQUIREMENT_RE.match(requirement):
        # A bare VCS or archive URL names its package only in #egg=.
        egg = EGG_NAME_RE.search(requirement)
        if not egg:
            return None
        return new_entry(egg.group(1), requirement, line, ecosystem, marker)
    match = PYTHON_NAME_RE.match(requirement)
    if not match:
        return None
    name, spec = match.groups()
    spec = spec.strip()
    if spec.startswith("(") and spec.endswith(")"):
        spec = spec[1:-1].strip()
    return new_entry(name, spec, line, ecosystem, marker)


# A lexical pass over TOML: comments, the four kinds of string, bare words and
# the punctuation that opens and closes tables, arrays and statements.
TOML_TOKEN_RE = re.compile(
    r"""(?P<comment>\#[^\n]*)"""
    r"""|(?P<string>\"{3}(?:[^\\]|\\.)*?\"{3,5}|'{3}.*?'{3,5}|"(?:[^"\\\n]|\\.)*"|'[^'\n]*')"""
    r"""|(?P<word>[A-Za-z0-9_-]+)"""
    r"""|(?P<mark>[\[\]{}=\n])""",
    re.DOTALL,
)
# The strings, key colons and brackets of a JSON document.
JSON_TOKEN_RE = re.compile(r'("(?:[^"\\]|\\.)*")(\s*:)?|[{}\[\]]')


def toml_positions(text, loads):
    """Yield (path, value, line) for the keys and value strings of a TOML document.

    A key or a [table] header yields its dotted path and a value of None. A
    string inside a value yields the path of the key that holds it and its
    decoded text. Comments yield nothing. tomllib has already accepted the
    document, so this only has to find where things are.
    """
    table = ()
    key = []
    header = None  # the parts of a [table] header while it is being read
    path = None  # the full key path once "=" is seen, so inside a value
    depth = 0
    line = 1
    for match in TOML_TOKEN_RE.finditer(text):
        kind, token = match.lastgroup, match.group()
        if kind == "comment":
            continue
        if kind == "string":
            # A multi-line string is located where its text starts.
            lead = len(token) - len(token.lstrip("\"'\\ \t\n"))
            start = line + token.count("\n", 0, lead)
            line += token.count("\n")
            if token[:3] not in ('"' * 3, "'" * 3) and (token[0] == "'" or "\\" not in token):
                value = token[1:-1]
            else:
                try:
                    value = loads("value = " + token)["value"]
                except ValueError:
                    continue
            if path is not None:
                yield path, value, start
            elif header is not None:
                header.append(value)
            else:
                key.append(value)
        elif kind == "word":
            if header is not None:
                header.append(token)
            elif path is None:
                key.append(token)
        elif token == "\n":
            line += 1
            if depth == 0:
                key, header, path = [], None, None
        elif path is not None:
            depth += (token in "[{") - (token in "]}")
        elif token == "=":
            path = table + tuple(key)
            yield path, None, line
        elif token == "[" and not key and header is None:
            header = []
        elif token == "]" and header:
            table = tuple(header)
            yield table, None, line


def pyproject_locator(text, loads):
    """Return a function that gives the source line of a key or of a string under it.

    locate(path) is the line of that key or table. locate(path, value) is the
    line of the string equal to value in the array at that key; a string that
    is written more than once is handed out in source order, once per call.
    """
    keys = {}
    strings = defaultdict(list)
    for path, value, line in toml_positions(text, loads):
        if value is None:
            for size in range(1, len(path) + 1):
                keys.setdefault(path[:size], line)
        else:
            strings[path, value].append(line)
            strings[None, value].append(line)
    cursors = defaultdict(int)

    def locate(path, value=None):
        # An inline table puts its keys and strings under the key that holds it.
        scopes = [path[:size] for size in range(len(path), 0, -1)]
        if value is None:
            return next((keys[scope] for scope in scopes if scope in keys), 1)
        for scope in scopes + [None]:
            lines = strings.get((scope, value))
            if lines:
                index = cursors[scope, value]
                cursors[scope, value] += 1
                return lines[min(index, len(lines) - 1)]
        return 1

    return locate


def package_json_lines(text):
    """Map each (section, package) of a package.json to the line of its key."""
    lines = {}
    path = []
    key = None
    line = 1
    counted = 0
    for match in JSON_TOKEN_RE.finditer(text):
        string, colon = match.groups()
        if colon:
            key = json.loads(string)
            if len(path) == 2:
                # Count only the text since the last key, so the file is read once.
                line += text.count("\n", counted, match.start())
                counted = match.start()
                lines[path[1], key] = line
        elif not string and match.group(0) in "{[":
            path.append(key)
        elif not string:
            path.pop()
    return lines


def load_requirements(text):
    """Join pip continuations and report each requirement on its first line."""
    entries = []
    lines = enumerate(text.splitlines(), 1)
    for line_number, line in lines:
        parts = []
        while line.endswith("\\") and not line.lstrip().startswith("#"):
            parts.append(line.strip("\\"))
            _, line = next(lines, (None, ""))
        if not line.lstrip().startswith("#"):
            parts.append(line)
        # pip-compile puts hash options after the marker, often on later lines.
        requirement = re.split(r"\s--hash(?:=|\s)", "".join(parts), maxsplit=1)[0]
        entry = parse_python_requirement(requirement, line_number)
        if entry:
            entries.append(entry)
    return entries


def _compare_version(current, comparison, target):
    comparisons = {
        "==": current == target,
        "!=": current != target,
        "<=": current <= target,
        ">=": current >= target,
        "<": current < target,
        ">": current > target,
    }
    return comparisons[comparison]


def _poetry_clause_applies(part):
    """Evaluate one comma-separated Poetry python clause against sys.version_info.

    Returns (applies: bool, parsed: bool). Unrecognized clauses conservatively
    return (True, False).
    """
    part = part.strip()
    if not part or part in ("*", "x", "X"):
        return True, True
    match = POETRY_PYTHON_RE.match(part)
    if not match:
        return True, False
    operator, version, wildcard = match.groups()
    op = operator or "=="
    numbers = [int(n) for n in version.split(".")]
    current3 = tuple(sys.version_info[:3])

    if wildcard:
        if op not in ("==", "!="):
            return True, False
        prefix = tuple(numbers)
        matched = current3[:len(prefix)] == prefix
        return (matched if op == "==" else not matched), True

    if op == "^":
        lower = (tuple(numbers) + (0, 0, 0))[:3]
        if numbers[0] > 0 or len(numbers) == 1:
            upper = (numbers[0] + 1, 0, 0)
        elif numbers[1] > 0 or len(numbers) == 2:
            upper = (0, numbers[1] + 1, 0)
        else:
            upper = (0, 0, numbers[2] + 1)
        return (lower <= current3 < upper), True

    if op == "~":
        lower = (tuple(numbers) + (0, 0, 0))[:3]
        if len(numbers) == 1:
            upper = (numbers[0] + 1, 0, 0)
        else:
            upper = (numbers[0], numbers[1] + 1, 0)
        return (lower <= current3 < upper), True

    if len(numbers) == 1:
        major = numbers[0]
        if op == "==":
            return (current3[0] == major), True
        if op == "!=":
            return (current3[0] != major), True
        if op == "<=":
            return (current3[0] <= major), True
        if op == ">":
            return (current3[0] > major), True
        return _compare_version(current3, op, (major, 0, 0)), True

    width = 3 if len(numbers) == 3 else 2
    current = tuple(sys.version_info[:width])
    target = tuple(numbers)
    return _compare_version(current, op, target), True


def eval_poetry_python(constraint):
    """Evaluate a Poetry ``python`` constraint with ``||`` unions and ``,`` intersections.

    Returns (applies: bool, fully_parsed: bool).
    """
    constraint = (constraint or "").strip()
    if not constraint or constraint == "*":
        return True, True
    branches = re.split(r"\|\|?", constraint)
    any_applies = False
    all_parsed = True
    for branch in branches:
        branch = branch.strip()
        if not branch:
            continue
        branch_applies = True
        for clause in branch.split(","):
            ok, parsed = _poetry_clause_applies(clause)
            if not parsed:
                all_parsed = False
            if not ok:
                branch_applies = False
        if branch_applies:
            any_applies = True
    return any_applies, all_parsed


def poetry_entry(name, value, line):
    """Read one Poetry dependency, given as a version string or a table."""
    marker = ""
    python_constraint = ""
    is_version_spec = True
    if isinstance(value, dict):
        if "version" in value:
            spec = str(value["version"])
        else:
            # A git, url, path or file source identifies the package, as a PEP 508
            # direct reference does; never rewrite it into a PyPI exact pin.
            spec = next(
                (str(value[key]) for key in ("git", "url", "path", "file") if key in value),
                "",
            )
            is_version_spec = False
        platform = str(value.get("platform", "")).strip()
        platform_clause = "sys_platform == '%s'" % platform if platform else ""
        raw_markers = str(value.get("markers", "")).strip()
        marker = " and ".join(clause for clause in (raw_markers, platform_clause) if clause)
        python_constraint = str(value.get("python", "")).strip()
    else:
        spec = value if isinstance(value, str) else ""
    if is_version_spec and re.match(r"^[0-9]+(?:\.[0-9A-Za-z-]+){0,3}$", spec):
        spec = "==" + spec
    return new_entry(name, spec, line, "python", marker, python_constraint=python_constraint)


def load_pyproject(text):
    """Read PEP 621 and common Poetry dependency tables with tomllib."""
    try:
        import tomllib

        data = tomllib.loads(text)
    except (ImportError, ValueError) as error:
        raise ValueError("could not parse pyproject.toml: %s" % error) from error

    locate = pyproject_locator(text, tomllib.loads)
    project = data.get("project", {})
    arrays = [(("project", "dependencies"), project.get("dependencies", []) or [])]
    for group, values in (project.get("optional-dependencies", {}) or {}).items():
        arrays.append((("project", "optional-dependencies", group), values or []))

    entries = []
    for path, values in arrays:
        for value in values:
            if isinstance(value, str):
                entry = parse_python_requirement(value, locate(path, value))
                if entry:
                    entries.append(entry)

    poetry = data.get("tool", {}).get("poetry", {}).get("dependencies", {}) or {}
    for name, value in poetry.items():
        if normalize_name(name) == "python":
            continue
        line = locate(("tool", "poetry", "dependencies", name))
        # A list holds one table per Python version or platform.
        for item in value if isinstance(value, list) else [value]:
            entries.append(poetry_entry(name, item, line))
    return entries


def load_package_json(text):
    """Read dependency sections from package.json."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise ValueError("could not parse package.json: %s" % error) from error

    lines = package_json_lines(text)
    optional = data.get("optionalDependencies")
    entries = []
    sections = (
        "dependencies",
        "devDependencies",
        "optionalDependencies",
        "peerDependencies",
    )
    for section in sections:
        dependencies = data.get(section, {}) or {}
        if not isinstance(dependencies, dict):
            continue
        for name, value in dependencies.items():
            # npm lets optionalDependencies override same-name dependencies.
            if section == "dependencies" and isinstance(optional, dict) and name in optional:
                continue
            spec = value if isinstance(value, str) else ""
            entries.append(new_entry(name, spec, lines.get((section, name), 1), "npm", section=section))
    return entries


# Longest marks first: the UTF-32 LE mark begins with the UTF-16 LE mark.
BYTE_ORDER_MARKS = (
    (codecs.BOM_UTF32_LE, "UTF-32"),
    (codecs.BOM_UTF32_BE, "UTF-32"),
    (codecs.BOM_UTF8, "UTF-8"),
    (codecs.BOM_UTF16_LE, "UTF-16"),
    (codecs.BOM_UTF16_BE, "UTF-16"),
)


def read_manifest(path):
    """Decode a manifest as the tool that owns it does, or refuse it by name."""
    try:
        data = path.read_bytes()
    except OSError as error:
        raise ValueError("could not read %s: %s" % (path, error)) from error

    mark = next((name for bom, name in BYTE_ORDER_MARKS if data.startswith(bom)), "")
    if path.name == "pyproject.toml":
        # TOML is UTF-8 with no byte order mark, and tomllib rejects one.
        codecs_by_mark = {"": "utf-8"}
    elif path.name == "package.json":
        # npm reads UTF-8 and skips its mark.
        codecs_by_mark = {"": "utf-8", "UTF-8": "utf-8-sig"}
    else:
        # pip skips a UTF-8 mark and decodes UTF-16, which Windows PowerShell
        # writes for `pip freeze > requirements.txt`.
        codecs_by_mark = {"": "utf-8", "UTF-8": "utf-8-sig", "UTF-16": "utf-16"}
    if mark not in codecs_by_mark:
        raise ValueError(
            "could not read %s: a %s byte order mark is not supported in %s; "
            "save the file as UTF-8 without a byte order mark" % (path, mark, path.name)
        )
    try:
        text = data.decode(codecs_by_mark[mark])
    except UnicodeDecodeError as error:
        raise ValueError("could not read %s: %s" % (path, error)) from error
    # Path.read_text() translated CRLF and CR; keep those files on the same lines.
    return text.replace("\r\n", "\n").replace("\r", "\n")


def load_manifest(path):
    """Select a parser from the manifest name."""
    text = read_manifest(path)

    if path.name == "package.json":
        return load_package_json(text)
    if path.name == "pyproject.toml":
        return load_pyproject(text)
    if path.name == "requirements.txt" or path.suffix == ".txt":
        return load_requirements(text)
    raise ValueError("unsupported manifest; use requirements.txt, pyproject.toml, or package.json")


def has_version_spec(entry):
    """Return whether an entry constrains or directly identifies a version."""
    spec = entry["spec"].strip()
    if entry["ecosystem"] == "npm":
        return not NPM_UNPINNED_RE.match(spec)
    return bool(spec and spec != "*")


def marker_applies(entry):
    """Evaluate simple Python-version markers and Poetry python constraints."""
    if entry["ecosystem"] != "python":
        return True
    python_constraint = entry.get("python_constraint", "")
    if python_constraint:
        applies, _ = eval_poetry_python(python_constraint)
        if not applies:
            return False

    marker = entry["marker"]
    if not marker or re.search(r"\s+or\s+", marker, re.I):
        return True

    for clause in re.split(r"\s+and\s+", marker, flags=re.IGNORECASE):
        match = PYTHON_MARKER_RE.match(clause.strip())
        if not match:
            continue
        full_version, comparison, requested = match.groups()
        width = 3 if full_version else 2
        current = tuple(sys.version_info[:width])
        requested_parts = tuple(int(part) for part in requested.split("."))
        target = (requested_parts + (0,) * width)[:width]
        if not _compare_version(current, comparison, target):
            return False
    return True


def non_python_version_marker(entry):
    """Return normalized marker clauses that describe a non-Python axis."""
    if entry["ecosystem"] != "python" or not entry["marker"]:
        return ""
    clauses = re.split(r"\s+(?:and|or)\s+", entry["marker"], flags=re.IGNORECASE)
    non_python_clauses = [
        " ".join(clause.split()).lower()
        for clause in clauses
        if not PYTHON_MARKER_RE.match(clause.strip())
    ]
    return " && ".join(sorted(non_python_clauses))


def has_differing_non_python_markers(left, right):
    """Return whether entries are split across distinct non-Python markers or unresolved Python splits."""
    left_marker = non_python_version_marker(left)
    right_marker = non_python_version_marker(right)
    if left_marker and right_marker and left_marker != right_marker:
        return True
    left_py = left.get("python_constraint", "")
    right_py = right.get("python_constraint", "")
    if left_py and right_py and left_py != right_py:
        _, left_parsed = eval_poetry_python(left_py)
        _, right_parsed = eval_poetry_python(right_py)
        if not (left_parsed and right_parsed):
            return True
    return False


def is_peer_dev_pair(left, right):
    """Return whether npm entries are the standard peer/development pair."""
    return {left["section"], right["section"]} == {
        "peerDependencies",
        "devDependencies",
    }


# npm classifies a registry spec with semver.valid(spec, loose=true) before it
# tries a range, so this follows node-semver's LOOSE grammar: any run of "v",
# "=" and spaces, three numeric parts, an optional prerelease and an optional
# build. Every dot-separated identifier must be non-empty; 18, 18.2 and 18.x are
# ranges. One loose form is declined on purpose: a prerelease with no hyphen
# (1.2.3beta), which strict semver rejects.
NPM_PRERELEASE_ID = r"(?:[0-9]*[A-Za-z-][0-9A-Za-z-]*|[0-9]+)"
NPM_BUILD_ID = r"[0-9A-Za-z-]+"
NPM_VERSION_RE = re.compile(
    r"[v= \t]*([0-9]+)\.([0-9]+)\.([0-9]+)"
    r"(?:-(%(pre)s(?:\.%(pre)s)*))?"
    r"(?:\+%(build)s(?:\.%(build)s)*)?" % {"pre": NPM_PRERELEASE_ID, "build": NPM_BUILD_ID}
)
NPM_MAX_LENGTH = 256
NPM_MAX_SAFE_INTEGER = 2 ** 53 - 1


def npm_exact_version(spec):
    """Return the version npm pins a spec to, in node-semver's normal form, or None.

    The normal form drops the "v" and "=" prefix, leading zeros of numeric parts
    and the build, which node-semver ignores when it compares two versions.
    """
    if len(spec) > NPM_MAX_LENGTH:
        return None
    match = NPM_VERSION_RE.fullmatch(spec)
    if not match:
        return None
    core = [int(part) for part in match.group(1, 2, 3)]
    if max(core) > NPM_MAX_SAFE_INTEGER:
        return None
    version = "%d.%d.%d" % tuple(core)
    if match.group(4):
        identifiers = []
        for identifier in match.group(4).split("."):
            if identifier.isdigit():
                if int(identifier) >= NPM_MAX_SAFE_INTEGER:
                    # node-semver compares these as lossy floats; do not guess.
                    return None
                identifier = str(int(identifier))
            identifiers.append(identifier)
        version += "-" + ".".join(identifiers)
    return version


def exact_pin(entry):
    """Return an exact version, or None for ranges and direct references."""
    spec = entry["spec"].strip()
    if entry["ecosystem"] == "npm":
        return npm_exact_version(spec)
    match = EXACT_PIN_RE.search(spec)
    if match and "*" not in match.group(1):
        return match.group(1)
    return None


def pins_conflict(left, right):
    """Compare numeric Python releases with PEP 440 zero padding."""
    a, b = exact_pin(left), exact_pin(right)
    if not a or not b:
        return False
    if left["ecosystem"] != "npm" and all(re.fullmatch(r"[0-9]+(?:\.[0-9]+)*", v) for v in (a, b)):
        return any(x.lstrip("0") != y.lstrip("0")
                   for x, y in zip_longest(a.split("."), b.split("."), fillvalue="0"))
    return a != b


def make_finding(severity, kind, entry, why, fix):
    """Create one finding in the public JSON shape."""
    return {
        "severity": severity,
        "kind": kind,
        "package": entry["package"],
        "line": entry["line"],
        "why": why,
        "fix": fix,
    }


def offline_findings(entries):
    """Run checks that read no state beyond the selected manifest."""
    findings = []
    stdlib_names = set(getattr(sys, "stdlib_module_names", ()))

    for entry in entries:
        package = entry["package"]
        remove_instead_of_pin = False
        if entry["ecosystem"] == "python":
            module_name = package.replace("-", "_")
            if package in BACKPORTS:
                # A known backport is the more specific, actionable root cause.
                remove_instead_of_pin = True
                findings.append(make_finding(
                    "high",
                    "abandoned-backport",
                    entry,
                    BACKPORTS[package] + " The old backport can conflict with supported runtimes.",
                    "Remove %s on supported Python versions. If an older runtime is required, guard the backport with a Python-version marker."
                    % package,
                ))
            elif module_name in stdlib_names:
                remove_instead_of_pin = True
                findings.append(make_finding(
                    "high",
                    "stdlib-shadowing",
                    entry,
                    "%s is provided by this Python runtime. Installing a package with the same name can shadow the maintained standard-library module."
                    % package,
                    "Remove %s from the manifest and import the standard-library module directly."
                    % package,
                ))

        if not has_version_spec(entry):
            if remove_instead_of_pin:
                fix = (
                    "Do not add a pin for %s. Remove it on supported Python versions, "
                    "or guard a required backport with a Python-version marker." % package
                )
            else:
                fix = (
                    "Pin %s to a reviewed version after checking the version installed "
                    "in the working environment." % package
                )
            findings.append(make_finding(
                "medium",
                "unpinned",
                entry,
                "%s has no usable version constraint, so a future install can resolve to different code."
                % package,
                fix,
            ))

    grouped = defaultdict(list)
    for entry in entries:
        grouped[(entry["ecosystem"], entry["package"])].append(entry)

    for (_ecosystem, package), package_entries in sorted(grouped.items()):
        if len(package_entries) < 2:
            continue
        comparable_pairs = [
            (left, right)
            for left, right in combinations(package_entries, 2)
            if not is_peer_dev_pair(left, right)
            and not has_differing_non_python_markers(left, right)
        ]
        if not comparable_pairs:
            continue
        conflicting_pairs = [
            (left, right)
            for left, right in comparable_pairs
            if pins_conflict(left, right)
        ]
        if conflicting_pairs:
            conflict_entries = conflicting_pairs[0]
            conflict_lines = ", ".join(str(item["line"]) for item in conflict_entries)
            findings.append(make_finding(
                "high",
                "conflicting-constraints",
                conflict_entries[1],
                "%s is pinned to incompatible exact versions on lines %s."
                % (package, conflict_lines),
                "Choose one compatible version for %s and keep a single constraint."
                % package,
            ))
        else:
            duplicate_entries = [
                entry
                for entry in package_entries
                if any(entry in pair for pair in comparable_pairs)
            ]
            lines = ", ".join(str(item["line"]) for item in duplicate_entries)
            representative = duplicate_entries[1]
            specs = {item["spec"] for item in duplicate_entries}
            detail = "the same constraint" if len(specs) == 1 else "separate constraints"
            findings.append(make_finding(
                "medium",
                "duplicate-constraint",
                representative,
                "%s appears on lines %s with %s. Multiple entries are easy to update inconsistently."
                % (package, lines, detail),
                "Keep one %s entry and combine any compatible constraints on that line."
                % package,
            ))

    return findings


def online_findings(entries):
    """Query PyPI only for exact pins after the user passes --online."""
    import urllib.parse
    import urllib.request

    findings = []
    checked = set()
    for entry in entries:
        version = exact_pin(entry)
        key = (entry["package"], version)
        if entry["ecosystem"] != "python" or not version or key in checked:
            continue
        checked.add(key)
        url = "https://pypi.org/pypi/%s/json" % urllib.parse.quote(entry["package"], safe="")
        request = urllib.request.Request(url, headers={"User-Agent": "dependency-doctor/1.0"})
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                payload = json.load(response)
        except (OSError, ValueError) as error:
            findings.append(make_finding(
                "low",
                "online-check-failed",
                entry,
                "PyPI could not be checked for %s==%s: %s" % (entry["package"], version, error),
                "Retry with --online when PyPI is reachable, or inspect the release on PyPI manually.",
            ))
            continue

        files = payload.get("releases", {}).get(version, [])
        if files and all(file_info.get("yanked", False) for file_info in files):
            reasons = sorted({
                (file_info.get("yanked_reason") or "").strip()
                for file_info in files
                if (file_info.get("yanked_reason") or "").strip()
            })
            reason = (" PyPI reason: " + "; ".join(reasons)) if reasons else ""
            findings.append(make_finding(
                "high",
                "yanked-release",
                entry,
                "%s==%s is fully yanked on PyPI.%s" % (entry["package"], version, reason),
                "Choose a non-yanked release of %s, test it, and update the exact pin."
                % entry["package"],
            ))
    return findings


def build_report(path, entries, use_online=False):
    """Run the checks and assemble the deterministic report."""
    active_entries = [entry for entry in entries if marker_applies(entry)]
    findings = offline_findings(active_entries)
    if use_online:
        findings.extend(online_findings(active_entries))
    findings.sort(key=lambda item: (item["line"], item["kind"], item["package"]))
    severity_counts = Counter(item["severity"] for item in findings)
    kind_counts = Counter(item["kind"] for item in findings)
    return {
        "file": str(path),
        "findings": findings,
        "summary": {
            "total": len(findings),
            "by_severity": dict(sorted(severity_counts.items())),
            "by_kind": dict(sorted(kind_counts.items())),
            "online": bool(use_online),
        },
    }


def print_human(report):
    """Render a compact report for direct terminal use."""
    print("Dependency Doctor: %s" % report["file"])
    if not report["findings"]:
        print("No findings.")
    for item in report["findings"]:
        print("\n%s [%s] %s (line %d)" % (
            item["severity"].upper(), item["kind"], item["package"], item["line"]
        ))
        print("  Why: %s" % item["why"])
        print("  Fix: %s" % item["fix"])
    print("\nSummary: %d finding(s)" % report["summary"]["total"])


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Diagnose dependency manifests locally; PyPI checks are opt-in."
    )
    parser.add_argument("manifest", help="requirements.txt, pyproject.toml, or package.json")
    parser.add_argument("--json", action="store_true", dest="as_json", help="emit JSON")
    parser.add_argument(
        "--online",
        action="store_true",
        help="query PyPI for fully yanked exact Python releases",
    )
    args = parser.parse_args(argv)
    path = Path(args.manifest)
    try:
        entries = load_manifest(path)
        report = build_report(path, entries, use_online=args.online)
    except ValueError as error:
        parser.error(str(error))

    if args.as_json:
        print(json.dumps(report, indent=2, sort_keys=False))
    else:
        print_human(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
