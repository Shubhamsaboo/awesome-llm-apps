#!/usr/bin/env python3
"""
arabic_doctor.py - deterministic checker and safe fixer for Arabic text.

    python3 arabic_doctor.py check FILE_OR_DIR ... [--json] [--ignore AR006,...]
    python3 arabic_doctor.py check - < draft.md
    python3 arabic_doctor.py fix FILE [--digits western|arabic-indic|keep]
                                      [--diff] [--write]

Finds the encoding and typography problems that LLM output, PDF copy-paste and
mixed Arabic/English documents commonly carry, and fixes the mechanical ones.
Code fences, inline code, URLs, e-mail addresses, HTML tags and Markdown link
targets are never inspected or changed.

Local only: Python 3.8+ standard library, no network, no model calls. `fix`
prints the result (or a diff) and only touches files when --write is given.
Exit codes: 0 ok, 1 findings at or above --fail-on, 2 usage error.
"""

import argparse
import difflib
import json
import os
import re
import sys
import unicodedata

VERSION = "1.0.0"
TEXT_EXTS = {".md", ".markdown", ".txt", ".rst", ".html", ".htm"}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv"}
SEV_RANK = {"info": 1, "warn": 2}

AR_LETTER = (
    "\u0621-\u063F\u0641-\u064A\u066E-\u06D3\u06D5\u06E5\u06E6\u06EE\u06EF"
    "\u06FA-\u06FF\u0750-\u077F\u08A0-\u08FF"
)
AR_LETTER_RE = "[" + AR_LETTER + "]"
HARAKAT = "\u064B-\u0652\u0670"
QURANIC_MARKS = "\u06D6-\u06ED"
ASCII_DIGITS = "0123456789"
ARABIC_INDIC = "\u0660\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668\u0669"
EXT_INDIC = "\u06F0\u06F1\u06F2\u06F3\u06F4\u06F5\u06F6\u06F7\u06F8\u06F9"

PERSIAN_TO_ARABIC = {
    "\u06CC": "\u064A",  # farsi yeh -> arabic yeh
    "\u06A9": "\u0643",  # keheh -> kaf
    "\u06BE": "\u0647",  # heh doachashmee -> heh
    "\u06C1": "\u0647",  # heh goal -> heh
}

# Segments that must never be inspected or modified.
PROTECTED_RE = re.compile(
    r"(^[ \t]*(?:```|~~~).*?^[ \t]*(?:```|~~~)[^\n]*$)"  # fenced block
    r"|(^[ \t]*(?:```|~~~).*\Z)"                           # unclosed fence
    r"|(`[^`\n]*`)"                                       # inline code
    r"|(\]\([^)\n]*\))"                                   # markdown link target
    r"|(<[A-Za-z/!][^>\n]*>)"                             # html tag
    r"|(https?://[^\s<>\"')\]]+|www\.[^\s<>\"')\]]+)"     # url
    r"|((?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+)",                   # e-mail
    re.MULTILINE | re.DOTALL,
)


def split_segments(text):
    """Return [(is_protected, start, string)] covering the whole text."""
    out = []
    pos = 0
    for m in PROTECTED_RE.finditer(text):
        if m.start() > pos:
            out.append((False, pos, text[pos:m.start()]))
        out.append((True, m.start(), m.group(0)))
        pos = m.end()
    if pos < len(text):
        out.append((False, pos, text[pos:]))
    return out


def line_is_arabic_dominant(text, start, end):
    ls = text.rfind("\n", 0, start) + 1
    le = text.find("\n", end)
    le = len(text) if le < 0 else le
    line = text[ls:le]
    ar = len(re.findall(AR_LETTER_RE, line))
    la = len(re.findall("[A-Za-z]", line))
    return ar > 0 and ar >= la


# --- rules -----------------------------------------------------------------
# Each rule: find(seg, text, base) -> iterator of (start, end, replacement|None)
# with offsets relative to seg; message/severity live in RULES.

def _presentation(seg, text, base, opts):
    for m in re.finditer("[\uFB50-\uFD3D\uFD40-\uFDFC\uFE70-\uFEFE]", seg):
        ch = m.group(0)
        norm = unicodedata.normalize("NFKC", ch)
        if norm == ch:
            continue
        yield m.start(), m.end(), norm.replace(" ", "")


def _persian(seg, text, base, opts):
    for m in re.finditer("[\u06CC\u06A9\u06BE\u06C1]", seg):
        yield m.start(), m.end(), PERSIAN_TO_ARABIC[m.group(0)]


def _tatweel(seg, text, base, opts):
    pat = "(?<=" + AR_LETTER_RE + ")\u0640+(?=" + AR_LETTER_RE + ")"
    for m in re.finditer(pat, seg):
        yield m.start(), m.end(), ""


def _invisible(seg, text, base, opts):
    for m in re.finditer("[\u200B\uFEFF\u00AD]", seg):
        # a BOM at the very start of the file is handled by encoding, leave it
        if base + m.start() == 0 and m.group(0) == "\uFEFF":
            continue
        yield m.start(), m.end(), ""


def _bidi_override(seg, text, base, opts):
    for m in re.finditer("[\u202A-\u202E\u2066-\u2069]", seg):
        yield m.start(), m.end(), None


def _digits(seg, text, base, opts):
    mode = opts.get("digits", "keep")
    families = {"western": ASCII_DIGITS, "arabic-indic": ARABIC_INDIC}
    for m in re.finditer(r"[^\s]+", seg):
        tok = m.group(0)
        if re.search("[A-Za-z]", tok):
            continue  # identifiers and versions such as GPT-4 keep their digits
        for d in re.finditer("[0-9\u0660-\u0669\u06F0-\u06F9]", tok):
            ch = d.group(0)
            fam = (
                "western" if ch in ASCII_DIGITS
                else "arabic-indic" if ch in ARABIC_INDIC else "persian"
            )
            rep = None
            if mode in families and fam != mode:
                value = (ASCII_DIGITS + ARABIC_INDIC + EXT_INDIC).index(ch) % 10
                rep = families[mode][value]
            yield m.start() + d.start(), m.start() + d.end(), rep, fam


def _punct(seg, text, base, opts):
    pat = "(?<=" + AR_LETTER_RE + r")([,;?])(?=\s|$)"
    table = {",": "\u060C", ";": "\u061B", "?": "\u061F"}
    for m in re.finditer(pat, seg, re.MULTILINE):
        if line_is_arabic_dominant(text, base + m.start(), base + m.end()):
            yield m.start(), m.end(), table[m.group(1)]


def _space_before(seg, text, base, opts):
    for m in re.finditer("(?<![ \t])[ \t]+(?=[\u060C\u061B\u061F])", seg):
        if m.start() > 0 and seg[m.start() - 1] != "\n":
            yield m.start(), m.end(), ""


def _space_after(seg, text, base, opts):
    pat = "([\u060C\u061B\u061F])(?=" + AR_LETTER_RE + ")"
    for m in re.finditer(pat, seg):
        yield m.start(), m.end(), m.group(1) + " "


def _elongation(seg, text, base, opts):
    pat = "(" + AR_LETTER_RE + r")\1{3,}"
    for m in re.finditer(pat, seg):
        yield m.start(), m.end(), None


def _orphan_mark(seg, text, base, opts):
    pat = "(?<![" + AR_LETTER + HARAKAT + QURANIC_MARKS + "\u0640])[" + HARAKAT + "]+"
    for m in re.finditer(pat, seg):
        yield m.start(), m.end(), None
    for m in re.finditer("([" + HARAKAT + r"])\1+", seg):
        yield m.start(), m.end(), m.group(1)


def _mixed_script(seg, text, base, opts):
    pat = (
        "(?:" + AR_LETTER_RE + "[A-Za-z0-9]|[A-Za-z0-9]" + AR_LETTER_RE + ")"
    )
    for m in re.finditer(pat, seg):
        yield m.start(), m.end(), None


RULES = [
    ("AR001", "warn", "Arabic presentation-form character (copied from a PDF or "
     "legacy font); breaks search, shaping and copy. NFKC maps it to the base letter.",
     _presentation, True),
    ("AR002", "warn", "Persian/Urdu letter inside Arabic text (looks the same, "
     "searches differently). Ignore this rule for genuine Persian or Urdu.",
     _persian, True),
    ("AR003", "info", "Tatweel (kashida) inside a word; usually decoration that "
     "breaks search and matching.", _tatweel, True),
    ("AR004", "warn", "Zero-width or soft-hyphen character inside text.",
     _invisible, True),
    ("AR005", "warn", "Bidi embedding/override control character (can reorder "
     "text invisibly); review manually.", _bidi_override, False),
    ("AR006", "info", "Digit style (Western, Arabic-Indic, Persian) mixed in one "
     "document.", _digits, False),
    ("AR007", "warn", "Latin punctuation after an Arabic word in an Arabic line; "
     "use the Arabic comma, semicolon or question mark.", _punct, True),
    ("AR008", "info", "Space before an Arabic comma, semicolon or question mark.",
     _space_before, True),
    ("AR009", "info", "No space after an Arabic comma, semicolon or question mark.",
     _space_after, True),
    ("AR010", "info", "Letter repeated four or more times (elongation).",
     _elongation, False),
    ("AR011", "warn", "Orphan or duplicated diacritic (harakat) mark.",
     _orphan_mark, True),
    ("AR012", "info", "Arabic letter glued to a Latin letter or digit; the "
     "display order can look wrong. Add a space, a hyphen or a tatweel.",
     _mixed_script, False),
]
RULE_INFO = {r[0]: r for r in RULES}


def analyze(text, ignore=(), opts=None):
    opts = opts or {}
    findings = []
    segments = split_segments(text)
    digit_families = {}
    for rule_id, sev, msg, fn, fixable in RULES:
        if rule_id in ignore:
            continue
        for protected, base, seg in segments:
            if protected:
                continue
            for item in fn(seg, text, base, opts):
                start, end, rep = item[0], item[1], item[2]
                if rule_id == "AR006":
                    digit_families.setdefault(item[3], []).append(base + start)
                    continue
                findings.append(_finding(text, rule_id, sev, msg,
                                         base + start, base + end, rep, fixable))
    if "AR006" not in ignore and len(digit_families) > 1:
        sev, msg = RULE_INFO["AR006"][1], RULE_INFO["AR006"][2]
        first = min(min(v) for v in digit_families.values())
        names = ", ".join("%s x%d" % (k, len(v)) for k, v in sorted(digit_families.items()))
        f = _finding(text, "AR006", sev, msg + " Found: " + names + ".",
                     first, first + 1, None, False)
        f["fix_hint"] = "run fix --digits western|arabic-indic"
        findings.append(f)
    findings.sort(key=lambda f: (f["line"], f["col"], f["rule"]))
    return findings


def _finding(text, rule_id, sev, msg, start, end, rep, fixable):
    line = text.count("\n", 0, start) + 1
    col = start - (text.rfind("\n", 0, start) + 1) + 1
    snippet = text[start:end]
    return {
        "rule": rule_id,
        "severity": sev,
        "line": line,
        "col": col,
        "text": snippet if snippet.isprintable() else
        " ".join("U+%04X" % ord(c) for c in snippet),
        "message": msg,
        "fixable": bool(fixable and rep is not None),
    }


def _apply_once(text, ignore, opts):
    for rule_id, sev, msg, fn, fixable in RULES:
        if rule_id in ignore:
            continue
        if rule_id == "AR006":
            if opts.get("digits", "keep") == "keep":
                continue
        elif not fixable:
            continue
        edits = []
        for protected, base, seg in split_segments(text):
            if protected:
                continue
            for item in fn(seg, text, base, opts):
                if item[2] is not None:
                    edits.append((base + item[0], base + item[1], item[2]))
        if not edits:
            continue
        parts = []
        pos = 0
        for start, end, rep_text in sorted(edits):
            if start < pos:
                continue
            parts.append(text[pos:start])
            parts.append(rep_text)
            pos = end
        parts.append(text[pos:])
        text = "".join(parts)
    return text


def apply_fixes(text, ignore=(), opts=None):
    """Apply every mechanical fix to unprotected text until nothing changes."""
    opts = opts or {}
    for _ in range(5):
        new = _apply_once(text, ignore, opts)
        if new == text:
            break
        text = new
    return text


def stats(text):
    ar = len(re.findall(AR_LETTER_RE, text))
    la = len(re.findall("[A-Za-z]", text))
    return {"arabic_letters": ar, "latin_letters": la,
            "arabic_ratio": round(ar / (ar + la), 3) if ar + la else 0.0}


# --- cli -------------------------------------------------------------------

def iter_files(paths):
    for p in paths:
        if p == "-":
            yield "-"
        elif os.path.isdir(p):
            for root, dirs, files in os.walk(p):
                dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
                for name in sorted(files):
                    if os.path.splitext(name)[1].lower() in TEXT_EXTS:
                        yield os.path.join(root, name)
        else:
            yield p


def read(path):
    if path == "-":
        return sys.stdin.buffer.read().decode("utf-8")
    with open(path, encoding="utf-8", newline="") as fh:
        return fh.read()


def parse_ignore(value):
    ids = {x.strip().upper() for x in value.split(",") if x.strip()}
    unknown = ids - set(RULE_INFO)
    if unknown:
        print("unknown rule id(s): %s" % ", ".join(sorted(unknown)), file=sys.stderr)
        raise SystemExit(2)
    return ids


def cmd_check(args):
    ignore = parse_ignore(args.ignore)
    report = []
    worst = 0
    for path in iter_files(args.paths):
        try:
            text = read(path)
        except (OSError, UnicodeDecodeError) as exc:
            print("skip %s: %s" % (path, exc), file=sys.stderr)
            continue
        findings = analyze(text, ignore)
        for f in findings:
            worst = max(worst, SEV_RANK[f["severity"]])
        report.append({"file": path, "stats": stats(text), "findings": findings})
    if args.json:
        print(json.dumps({"version": VERSION, "files": report},
                         ensure_ascii=False, indent=2))
    else:
        total = 0
        for item in report:
            for f in item["findings"]:
                total += 1
                print("%s:%d:%d %s [%s] %r %s%s" % (
                    item["file"], f["line"], f["col"], f["rule"], f["severity"],
                    f["text"], f["message"], " (fixable)" if f["fixable"] else ""))
        print("%d finding(s) in %d file(s)" % (total, len(report)))
    return 1 if worst >= SEV_RANK[args.fail_on] else 0


def cmd_fix(args):
    ignore = parse_ignore(args.ignore)
    opts = {"digits": args.digits}
    if args.path == "-" and args.write:
        print("--write needs a file path", file=sys.stderr)
        return 2
    try:
        text = read(args.path)
    except (OSError, UnicodeDecodeError) as exc:
        print("cannot read %s: %s" % (args.path, exc), file=sys.stderr)
        return 2
    fixed = apply_fixes(text, ignore, opts)
    if args.write:
        if fixed != text:
            with open(args.path, "w", encoding="utf-8", newline="") as fh:
                fh.write(fixed)
        print("%s: %s" % (args.path, "fixed" if fixed != text else "no change"),
              file=sys.stderr)
    elif args.diff:
        sys.stdout.writelines(difflib.unified_diff(
            text.splitlines(True), fixed.splitlines(True),
            "a/" + args.path, "b/" + args.path))
    else:
        sys.stdout.write(fixed)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="report problems")
    c.add_argument("paths", nargs="+")
    c.add_argument("--json", action="store_true")
    c.add_argument("--ignore", default="", help="comma list of rule ids")
    c.add_argument("--fail-on", choices=["info", "warn"], default="warn")
    c.set_defaults(fn=cmd_check)
    f = sub.add_parser("fix", help="apply mechanical fixes")
    f.add_argument("path")
    f.add_argument("--ignore", default="")
    f.add_argument("--digits", choices=["keep", "western", "arabic-indic"],
                   default="keep")
    f.add_argument("--diff", action="store_true")
    f.add_argument("--write", action="store_true",
                   help="modify the file in place (default prints to stdout)")
    f.set_defaults(fn=cmd_fix)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
