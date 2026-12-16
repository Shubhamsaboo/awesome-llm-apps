"""Deterministic, offline validation for generated tank controllers.

The agent writes a JavaScript controller; before anything is saved (let
alone uploaded) the code passes through these checks. They are purely
static: no code is executed, no network is touched, and the same input
always produces the same verdict, which makes them unit-testable
without an API key.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

MAX_CONTROLLER_BYTES = 64 * 1024

# A controller runs inside the arena simulator. Anything that reaches
# outside it (network, process, dynamic code evaluation) has no place
# in a tank commander and is rejected outright.
FORBIDDEN_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"\brequire\s*\(", "require() is not available inside the arena"),
    (r"^\s*import\s", "import statements are not available inside the arena"),
    (r"\bprocess\s*\.", "process access is not available inside the arena"),
    (r"\beval\s*\(", "eval() is forbidden in controllers"),
    (r"\bFunction\s*\(", "the Function constructor is forbidden in controllers"),
    (r"\bfetch\s*\(", "network access (fetch) is forbidden in controllers"),
    (r"\bXMLHttpRequest\b", "network access (XMLHttpRequest) is forbidden in controllers"),
    (r"\bWebSocket\b", "network access (WebSocket) is forbidden in controllers"),
    (r"while\s*\(\s*true\s*\)", "infinite loop: while (true) would hang the simulation"),
    (r"for\s*\(\s*;\s*;\s*\)", "infinite loop: for (;;) would hang the simulation"),
)


@dataclass
class CheckResult:
    ok: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def extract_code_block(markdown: str) -> str | None:
    """Return the first fenced js/javascript code block, or None."""
    match = re.search(r"```(?:js|javascript)\s*\n(.*?)```", markdown, re.DOTALL)
    if match:
        return match.group(1).strip()
    match = re.search(r"```\s*\n(.*?)```", markdown, re.DOTALL)
    if match:
        return match.group(1).strip()
    return None


def _strip_strings_and_comments(source: str) -> str:
    """Blank out string literals and comments so bracket counting is honest."""
    out: list[str] = []
    i, n = 0, len(source)
    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            while i < n and source[i] != "\n":
                i += 1
            continue
        if ch == "/" and nxt == "*":
            i += 2
            while i + 1 < n and not (source[i] == "*" and source[i + 1] == "/"):
                i += 1
            i += 2
            continue
        if ch in ("'", '"', "`"):
            quote = ch
            i += 1
            while i < n and source[i] != quote:
                if source[i] == "\\":
                    i += 1
                i += 1
            i += 1
            out.append('""')
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _brackets_balanced(source: str) -> bool:
    pairs = {")": "(", "]": "[", "}": "{"}
    stack: list[str] = []
    for ch in source:
        if ch in "([{":
            stack.append(ch)
        elif ch in pairs:
            if not stack or stack.pop() != pairs[ch]:
                return False
    return not stack


def check_controller(source: str) -> CheckResult:
    """Validate controller source. Returns errors (blocking) and warnings."""
    errors: list[str] = []
    warnings: list[str] = []

    if not source or not source.strip():
        return CheckResult(ok=False, errors=["controller is empty"])

    size = len(source.encode("utf-8"))
    if size > MAX_CONTROLLER_BYTES:
        errors.append(f"controller is {size} bytes; limit is {MAX_CONTROLLER_BYTES}")

    stripped = _strip_strings_and_comments(source)

    for pattern, message in FORBIDDEN_PATTERNS:
        if re.search(pattern, stripped, re.MULTILINE):
            errors.append(message)

    if not _brackets_balanced(stripped):
        errors.append("unbalanced brackets/braces/parentheses")

    if not re.search(r"\bfunction\b|=>|\bexport\b", stripped):
        errors.append("no function or export found; a controller must define its logic")

    if "TODO" in source or "FIXME" in source:
        warnings.append("controller still contains TODO/FIXME markers")

    if size < 200:
        warnings.append("controller is very small; it probably does not handle many situations")

    return CheckResult(ok=not errors, errors=errors, warnings=warnings)
