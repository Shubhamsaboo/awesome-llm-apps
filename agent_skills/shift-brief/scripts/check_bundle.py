#!/usr/bin/env python3
"""Check a shift-brief bundle before a fresh agent cold-starts from it.

  check_bundle.py <bundle-dir> [--user NAME ...] [--json]

Deterministic, stdlib only, offline. Reads the bundle folder and nothing else;
never runs the commands it finds. Checks what a cold-start agent would trip on
and what must not leave the machine:

  structure  START_HERE.md, BRIEF.md and MANIFEST.md exist
  manifest   every row has a known class; include rows exist under files/ and
             match their sha256 prefix; other rows say how to get the file;
             every file under files/ is listed; files over 1 MB are flagged
  refs       file paths quoted in BRIEF.md / START_HERE.md are in the bundle
             or the manifest
  criteria   BRIEF.md has an acceptance table and every row has a command in
             backticks and a non-empty expected result
  prompt     START_HERE.md has the paste-in prompt and it points at BRIEF.md
  sanitize   secrets, credential files, .git/ and caches, absolute paths with
             a username, the names passed with --user, notebook outputs

Exit 0 when there are no errors (warnings allowed), 1 when there are, 2 on bad usage.
"""
import argparse, hashlib, json, os, re, sys

DOCS = ("START_HERE.md", "BRIEF.md", "MANIFEST.md")
LARGE = 1_000_000  # bytes; references/bundle.md: include text files under ~1 MB
READ_LIMIT = 50_000_000  # bytes; a notebook with plots easily has several MB, so do not stop at LARGE
CLASSES = {"include", "link", "regenerate", "manifest-only"}
# `API_KEY=...`, `db_password: ...`, `clientSecret = "..."`, `"api_key": "..."`; a notebook stores its quotes as \"
CREDENTIAL = re.compile(  # skillscan:allow
    r"(?i)((?:api|access|secret|private)[_-]?key|secret|token|passw(?:or)?d|bearer)\b(\\?['\"])?\s*(?:=|:=?)\s*"
    r"(\\?['\"])?([A-Za-z0-9_\-./+]{8,})([(\[])?")
CODE_FILE = re.compile(r"(?i)\.(py|ipynb|[cm]?[jt]sx?|java|kt|scala|go|rs|rb|php|cs|c|cc|cpp|h|hpp|swift|dart|lua|r|jl)$")
JWT_LIKE = re.compile(r"^eyJ[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{4,}")
ATTR_REF = re.compile(r"^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+$")
CALL_TARGET = re.compile(r"^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*$")
# An environment lookup reads the value where the code runs, so the file does not hold it. Only these are lookups:
# NAME["VAR"], NAME("VAR") and NAME.VAR for the names below, with a plain variable name and nothing else inside.
ENV_INDEX = {"os.environ", "process.env", "import.meta.env"}
ENV_CALL = {"os.environ.get", "os.getenv", "os.Getenv", "os.LookupEnv", "System.getenv", "Deno.env.get", "ENV.fetch"}
ENV_MEMBER = re.compile(r"(?:process\.env|import\.meta\.env)\.[A-Za-z_]\w*")
ENV_VAR = re.compile(r"""\s*(\\?["'])[A-Za-z_]\w*\1\s*""")  # a notebook stores its quotes as \"
# What a lookup falls back to is in the file: os.getenv("TOKEN", "literal"), process.env.TOKEN || "literal"
LITERAL = r"""\s*\\?["'](?P<literal>[^"'\\\s]{8,})"""
DEFAULT_ARG = re.compile(r"," + LITERAL)
ALTERNATIVE = re.compile(r"\s*(?:\|\||\?\?|\?:|\bor\b)" + LITERAL)
# After a lookup that stands alone: closing brackets and separators, the end of a /* comment */, nothing else
CLOSERS = re.compile(r"[\s;,)\]}]*")
ENDS_VALUE = re.compile(r"[;,)\]}]")
BLANK = re.compile(r"\s*")
LOOK_AHEAD = 20  # lines read after a lookup to find the next token; if there is none in them, the lookup is reported
# The lines after a lookup with no `;`, `,` or closing bracket behind it may go on with the expression (see _goes_on)
COMMENT_MARKER = re.compile(r"#|//|(?:\*|--)(?=\s|$)")
WORD = re.compile(r"[A-Za-z_$][\w$]*", re.ASCII)
GOES_ON_WORDS = frozenset("or and if else in is not instanceof as satisfies match".split())
# `if not api_key:`, `if (!token) {` and `else:` start a statement. `if PROD else "literal"` does not.
STATEMENT = re.compile(r"if\b(?![\w \t.!=<>]*\b(?:else|lambda)\b)[\w \t.!=<>]*:(?!=)|if[ \t]*\([\w \t.!=<>&|]*\)[ \t]*\{|else[ \t]*:(?!=)", re.ASCII)
# In a Markdown file a lookup passes only in a fenced code block of a programming language. A block tagged yaml, ini,
# env, json, sh or text, or not tagged, shows a config file as often as code, and a value there is a value.
NOTEBOOK = re.compile(r"\.ipynb$", re.ASCII | re.I)
MARKDOWN_FILE = re.compile(r"\.(md|markdown)$", re.ASCII | re.I)
CODE_FENCE = frozenset("py python python3 js javascript jsx mjs cjs ts typescript tsx mts cts java kt kotlin scala go golang rs rust "
                       "rb ruby php cs csharp c cc cpp c++ h hpp swift dart lua r jl julia".split())
FENCE = re.compile(r"( {0,3})(`{3,}|~{3,})(.*)")
# Where CommonMark and this reader could disagree about what is inside a code block, no block is followed from there on
# (see code_blocks). str.splitlines() also ends a line at these, CommonMark does not.
OTHER_LINE_ENDS = re.compile(r"[\x0b\x0c\x1c-\x1e\x85\u2028\u2029]")
HTML_LINE = re.compile(r" {0,3}<[A-Za-z/!?]")
HTML_UNTIL_ITS_END = re.compile(r" {0,3}<(?:!|\?|(?:script|pre|style|textarea)(?![A-Za-z0-9-]))", re.I)
COMMENT_PREFIX = re.compile(r'^\s*["\']?\s*(?:#|//|/\*|\*\s|--\s)')
SECRETS = [  # skillscan:allow (patterns from references/sanitize.md)
    (r"(?i)\bbearer\s+(?=[A-Za-z_\-./+]*[0-9])[A-Za-z0-9_\-./+]{16,}", "bearer token"),
    (r"\bsk-[A-Za-z0-9_\-]{20,}", "sk- API key"),
    (r"\bghp_[A-Za-z0-9]{30,}", "GitHub token"),
    (r"\bAKIA[0-9A-Z]{16}\b", "AWS access key id"),
    (r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "private key"),
    (r"\bhf_[A-Za-z0-9]{30,}", "Hugging Face token"),
]
PLACEHOLDER = re.compile(r"(?i)<[^>]*>|\.\.\.|x{6,}|your[_-]|example|placeholder|change[_-]?me|replace[_-]")
ABS_PATH = re.compile(r"(?:/Users/|/home/|[A-Za-z]:[\\/]+Users[\\/]+)([A-Za-z0-9._-]+)")
GENERIC_USERS = {"you", "user", "username", "me", "name", "shared", "public", "runner"}
CRED_NAMES = re.compile(r"(?i)^(\.env(\..+)?|.+\.pem|.+\.key|id_rsa.*|id_ed25519.*|credentials.*|\.netrc|\.npmrc|\.pypirc)$")  # skillscan:allow
ENV_OK = re.compile(r"(?i)^\.env\.(example|sample|template)$")
JUNK_DIRS = {".git", "__pycache__", ".ipynb_checkpoints", ".DS_Store"}
FILE_TOKEN = re.compile(r"^[\w.\-/]*[A-Za-z_][\w.\-/]*\.[A-Za-z][A-Za-z0-9]{0,5}$")  # `0.7333` and `1.0` are numbers, not files
VAGUE = re.compile(r"(?i)^(it )?(works|passes|looks (good|right)|ok|done|no errors?)\.?$")


def table(text, heading=None):
    """Rows of the first markdown table (under `heading` if given) as dicts keyed by lowercased header."""
    lines = text.splitlines()
    if heading:
        start = next((i for i, l in enumerate(lines) if l.strip().lower().lstrip("#").strip() == heading), None)
        if start is None:
            return None
        lines = lines[start + 1:]
        end = next((i for i, l in enumerate(lines) if l.startswith("#")), len(lines))
        lines = lines[:end]
    rows = [l.strip() for l in lines if l.strip().startswith("|")]
    if len(rows) < 2:
        return None if heading else []
    cells = lambda r: [c.strip() for c in r.strip("|").split("|")]
    head = [h.lower() for h in cells(rows[0])]
    out = []
    for r in rows[1:]:
        c = cells(r)
        if all(re.fullmatch(r":?-{2,}:?", x or "--") for x in c):
            continue
        out.append(dict(zip(head, c + [""] * (len(head) - len(c)))))
    return out


def col(row, *keys):
    return next((v for k, v in row.items() if any(key in k for key in keys)), "")


def strip_ticks(s):
    return s.strip().strip("`").strip()


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


def read_text(p):
    if os.path.getsize(p) > READ_LIMIT:
        return None
    try:
        return open(p, encoding="utf-8").read()
    except (UnicodeDecodeError, OSError):
        return None


def _in_backticks(line, start, end):
    """Return True when line[start:end] sits inside an inline Markdown code span."""
    before = line[:start]
    return before.count("`") % 2 == 1 and "`" in line[end:]


def _in_comment(line, start):
    """Return True when the match occurs inside a code comment."""
    prefix = line[:start]
    if COMMENT_PREFIX.match(prefix):
        return True
    return bool(re.search(r"(?:^|\s)(?:#|//|/\*)\s", prefix))


def code_blocks(text, lines):
    """For each line of a Markdown file: the number of the fenced code block of a programming language it is in, else None.

    CommonMark 0.31.2, section 4.5. A block is followed only where there is no doubt about it: the fence is indented at
    most 3 spaces, has its closing fence at the same indentation before the file ends, and no line in it is indented
    less (it would end a list item, and the block with it). At anything else that may open or close a block this reader
    does not see, it stops, and every line from there on is read as before: a fence after a list or quote marker, a tab
    or 4 spaces, backticks with a backtick in the info string, a closing fence with another indentation, and an HTML
    block that a blank line does not end (<!-- -->, <script>, <pre>, <style>, <textarea>, <? ?>, <!X>).
    """
    blocks = [None] * len(lines)
    if OTHER_LINE_ENDS.search(text):
        return blocks
    fence, html, number = None, False, 0
    for i, line in enumerate(lines):
        m = FENCE.fullmatch(line)
        if fence:
            indent, mark, is_code, start = fence
            closes = m and m.group(2)[0] == mark[0] and len(m.group(2)) >= len(mark) and not m.group(3).strip()
            if closes and m.group(1) == indent:
                fence = None
            elif closes or (line.strip() and not line.startswith(indent)) or "\t" in line[:len(line) - len(line.lstrip())]:
                blocks[start:i] = [None] * (i - start)
                return blocks
            elif is_code:
                blocks[i] = number
        elif not line.strip():
            html = False
        elif html:
            continue
        elif m and not (m.group(2)[0] == "`" and "`" in m.group(3)):
            number += 1
            info = m.group(3).split()
            fence = m.group(1), m.group(2), bool(info) and info[0].lower() in CODE_FENCE, i
        elif "```" in line or "~~~" in line or HTML_UNTIL_ITS_END.match(line):
            return blocks
        elif HTML_LINE.match(line):
            html = True
    if fence:
        blocks[fence[3]:] = [None] * (len(lines) - fence[3])
    return blocks


def _lookup(line, m):
    """Return the end offset of an environment lookup and any literal fallback.

    (None, None) if the value is not one lookup: `os.getenv(name)`, `settings.env.token`, `process.env.KEY.trim()`.
    """
    value, opener, pos = m.group(4), m.group(5), m.end()
    if opener:
        if value not in (ENV_INDEX if opener == "[" else ENV_CALL):
            return None, None
        var = ENV_VAR.match(line, pos)
        if not var:
            return None, None
        pos = var.end()
        default = DEFAULT_ARG.match(line, pos) if opener == "(" else None
        if default:
            return None, default.group("literal")
        if line[pos:pos + 1] != ("]" if opener == "[" else ")"):
            return None, None
        pos += 1
    elif not ENV_MEMBER.fullmatch(value):
        return None, None
    alternative = ALTERNATIVE.match(line, pos)
    return pos, alternative.group("literal") if alternative else None


def _goes_on(lines, i, blocks, in_comment):
    """Do the lines after lines[i] go on with an expression that ends lines[i], as `|| "literal"` does after `process.env.KEY`?

    The first token after it decides, past blank lines and `#` or `//` comment lines. It ends the expression only if it
    is a closing bracket, a line that is `...` or `*/`, or a word that starts a statement. Anything else goes on: an
    operator, a dot, an opening bracket, a quote, a digit, a `/*` comment that does not end on its line, and the words
    in GOES_ON_WORDS. In a comment the marker of each line is skipped first. In a Markdown file the reading stops at the
    end of the code block. After LOOK_AHEAD lines without a token the answer is yes: the lookup is reported, as before.
    """
    for j in range(i + 1, min(len(lines), i + 1 + LOOK_AHEAD)):
        if blocks and blocks[j] != blocks[i]:
            return False
        rest = lines[j].strip()
        marker = COMMENT_MARKER.match(rest) if in_comment else None
        rest = rest[marker.end():].strip() if marker else rest
        while rest.startswith("/*") and "*/" in rest[2:]:  # a comment that ends on its line; one that does not goes on
            rest = rest[rest.index("*/", 2) + 2:].strip()
        if not rest or rest.startswith(("#", "//")):
            continue
        if rest[0] in ")]}" or rest in ("...", "*/"):
            return False
        word = WORD.match(rest)
        return not word or (word.group() in GOES_ON_WORDS and not STATEMENT.match(rest))
    return len(lines) > i + 1 + LOOK_AHEAD


def stands_alone(lines, i, blocks=None):
    """A function for assigns_credential: is the lookup that ends at lines[i][end] all there is to the value?"""
    line = lines[i]

    def alone(end, in_comment):
        pos = CLOSERS.match(line, end).end()
        ended = ENDS_VALUE.search(line, end, pos)  # a `;`, a `,` or a closing bracket: no later line adds to the value
        if line.startswith("*/", pos):
            pos += 2
        if BLANK.match(line, pos).end() != len(line):
            return False
        return bool(ended) or not _goes_on(lines, i, blocks, in_comment)
    return alone


def assigns_credential(line, in_code, alone=None):
    """Does the line give a credential a literal value? `api_key=key` and `token = os.environ[...]` do not.

    `alone` is given where an environment lookup is code, also in a comment: for a line of a code file and of a
    programming-language code block in a Markdown file (see stands_alone). It is None for a config or text file and
    for Markdown prose, where `password=process.env.Summer2026` sets a password.
    """
    for m in CREDENTIAL.finditer(line):
        name, key_quote, quote, value, call = m.groups()
        is_jwt = bool(JWT_LIKE.match(value))
        end = literal = None
        if not quote and not is_jwt:
            end, literal = _lookup(line, m)
            # os.getenv("TOKEN", "literal") and process.env.TOKEN || "literal" hold the literal, wherever they stand
            if literal and not PLACEHOLDER.search(literal) and (JWT_LIKE.match(literal) or re.search(r"[0-9]", literal)):
                return True
        # A placeholder in the variable name says nothing about the fallback.
        if PLACEHOLDER.search(m.group(0)):
            continue
        in_comment = bool(in_code or alone) and _in_comment(line, m.start())
        if end is not None and not literal and alone and alone(end, in_comment):
            continue
        in_code_expr = bool(in_code) and not in_comment
        in_inline_code = not in_code and _in_backticks(line, m.start(), m.end())
        if call and not quote and not is_jwt:
            if in_code_expr and CALL_TARGET.fullmatch(value):
                continue
            if in_inline_code and re.fullmatch(r"[A-Za-z_]+(?:\.[A-Za-z_]+)*", value):
                continue
        if in_code_expr and not quote and not is_jwt and ATTR_REF.fullmatch(value):  # settings.api_key
            continue
        if key_quote and name.lower() == "token" and len(value) < 16:  # {"token": "Covid-19"} in a dataset
            continue
        if is_jwt or re.search(r"[0-9]", value):
            return True
        # Without a digit it may be a word (a translation, a default like postgres) or, in code, a variable.
        plain_name = not key_quote and not re.match(r"[\w-]", line[max(m.start() - 1, 0):m.start()])
        if plain_name and (quote or not in_code_expr):
            return True
    return False


def check(bundle, users=()):
    found = []
    add = lambda level, code, where, msg: found.append({"level": level, "code": code, "where": where, "msg": msg})
    docs = {}
    for d in DOCS:
        p = os.path.join(bundle, d)
        if os.path.isfile(p):
            docs[d] = read_text(p) or ""
        else:
            add("error", "MISSING_DOC", d, "required document is missing")

    # every file in the bundle, relative, forward slashes
    all_files = []
    for root, dirs, files in os.walk(bundle):
        for j in [x for x in dirs if x in JUNK_DIRS]:
            add("error", "JUNK", os.path.relpath(os.path.join(root, j), bundle).replace(os.sep, "/") + "/", "history or cache folder; exclude it")
            dirs.remove(j)
        all_files += [os.path.relpath(os.path.join(root, f), bundle).replace(os.sep, "/") for f in files]
    payload = {f[len("files/"):] for f in all_files if f.startswith("files/")}

    listed = set()
    for i, row in enumerate(table(docs.get("MANIFEST.md", "")) or [], 1):
        path = strip_ticks(col(row, "path"))
        cls = strip_ticks(col(row, "class")).lower()
        how = col(row, "how", "get", "source")
        where = "MANIFEST.md row %d (%s)" % (i, path or "?")
        listed.add(path)
        if cls not in CLASSES:
            add("error", "MANIFEST_CLASS", where, "class %r is not one of %s" % (cls, ", ".join(sorted(CLASSES))))
            continue
        if cls == "include":
            rel = strip_ticks(how)[len("files/"):] if strip_ticks(how).startswith("files/") else path
            listed.add(rel)
            p = os.path.join(bundle, "files", rel)
            if not os.path.isfile(p):
                add("error", "INCLUDE_MISSING", where, "marked include but files/%s is not in the bundle" % rel)
                continue
            want = re.sub(r"[^0-9a-f]", "", col(row, "sha").lower())
            if len(want) >= 6 and not sha256(p).startswith(want):
                add("error", "SHA_MISMATCH", where, "sha256 starts %s, manifest says %s" % (sha256(p)[:12], want))
        elif cls == "regenerate" and "`" not in how:
            add("error", "NO_SOURCE", where, "regenerate row needs the command in backticks")
        elif cls in ("link", "manifest-only") and strip_ticks(how) in ("", "-", "–", "?"):
            add("error", "NO_SOURCE", where, "%s row does not say where to get the file" % cls)
    for f in sorted(payload - listed):
        add("error", "UNLISTED", "files/" + f, "in the bundle but not in MANIFEST.md, so nobody reviewed it")
    for f in sorted(payload):
        size = os.path.getsize(os.path.join(bundle, "files", f))
        if size > LARGE:
            add("warn", "LARGE_FILE", "files/" + f, "%.1f MB: include only the slice the task reads, or make it manifest-only, unless the receiver has no other way to get it" % (size / 1e6))

    bundle_paths = set(all_files) | {"files/" + x for x in payload} | payload | listed
    bundle_paths |= {p.rsplit("/", 1)[-1] for p in bundle_paths}  # a bare `eval.py` may name files/src/eval.py
    for d in ("BRIEF.md", "START_HERE.md"):
        for tok in sorted(set(re.findall(r"`([^`\s]+)`", docs.get(d, "")))):
            tok = tok.rstrip(".,:;")
            if FILE_TOKEN.match(tok) and not tok.startswith(("http", "-")) and tok.lstrip("./") not in bundle_paths:
                add("warn", "REF_MISSING", d, "mentions `%s`, which is neither in the bundle nor in MANIFEST.md" % tok)

    if "BRIEF.md" in docs:
        rows = table(docs["BRIEF.md"], "acceptance criteria")
        if not rows:
            add("error", "CRITERIA_MISSING", "BRIEF.md", "no table under '## Acceptance criteria'")
        for i, row in enumerate(rows or [], 1):
            cmd, exp = col(row, "command"), col(row, "expect")
            if "`" not in cmd or not strip_ticks(cmd):
                add("error", "CRITERIA_VAGUE", "BRIEF.md criterion %d" % i, "no command in backticks: %r" % cmd)
            if not exp.strip() or VAGUE.match(strip_ticks(exp)):
                add("error", "CRITERIA_VAGUE", "BRIEF.md criterion %d" % i, "expected result must say what output to see, got %r" % exp)

    if "START_HERE.md" in docs:
        m = re.search(r"(?im)^#+\s*paste this into your (ai )?agent\s*$", docs["START_HERE.md"])
        if not m:
            add("error", "NO_PROMPT", "START_HERE.md", "no '## Paste this into your AI agent' section")
        elif "BRIEF.md" not in docs["START_HERE.md"][m.end():]:
            add("error", "NO_PROMPT", "START_HERE.md", "the paste-in prompt does not tell the agent to read BRIEF.md")

    names = [u for u in users if u]
    for f in sorted(all_files):
        base = f.rsplit("/", 1)[-1]
        if CRED_NAMES.match(base) and not ENV_OK.match(base):
            add("error", "CRED_FILE", f, "credential file; ship a placeholder (.env.example) instead")
        if os.path.getsize(os.path.join(bundle, f)) > READ_LIMIT:
            add("warn", "NOT_READ", f, "over %d MB, so not searched for secrets, paths and names" % (READ_LIMIT / 1e6))
        text = read_text(os.path.join(bundle, f))
        if text is None:
            continue
        if base.endswith(".ipynb"):
            try:
                if any(c.get("outputs") for c in json.loads(text).get("cells", [])):
                    add("warn", "NOTEBOOK_OUTPUT", f, "notebook still has outputs; strip them unless they are meant to travel")
            except ValueError:
                pass
        lines = text.splitlines()
        is_code = CODE_FILE.search(base)
        blocks = code_blocks(text, lines) if MARKDOWN_FILE.search(base) else None
        # Notebook lines are JSON strings. Keep the existing treatment of their comments.
        source_file = is_code and not NOTEBOOK.search(base)
        for n, line in enumerate(lines, 1):
            in_source = source_file or (blocks and blocks[n - 1])
            alone = stands_alone(lines, n - 1, blocks) if in_source else None
            if assigns_credential(line, is_code, alone):
                add("error", "SECRET", "%s:%d" % (f, n), "credential assignment")
            for pat, label in SECRETS:
                m = re.search(pat, line)
                if m and not PLACEHOLDER.search(m.group(0)):
                    add("error", "SECRET", "%s:%d" % (f, n), label)
            for m in ABS_PATH.finditer(line):
                if m.group(1).lower() not in GENERIC_USERS:
                    add("error", "ABS_PATH", "%s:%d" % (f, n), "absolute path with a username: %s" % m.group(0))
            for u in names:
                if re.search(r"(?i)(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(u), line):
                    add("error", "USERNAME", "%s:%d" % (f, n), "contains %r" % u)
    return found


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("bundle")
    ap.add_argument("--user", action="append", default=[], help="a name that must not appear (repeatable), e.g. your login")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if not os.path.isdir(a.bundle):
        print("not a directory: %s" % a.bundle, file=sys.stderr)
        return 2
    found = check(a.bundle, a.user)
    errors = sum(f["level"] == "error" for f in found)
    if a.json:
        print(json.dumps({"errors": errors, "warnings": len(found) - errors, "findings": found}, indent=2))
    else:
        for f in found:
            print("%-5s %-16s %s: %s" % (f["level"].upper(), f["code"], f["where"], f["msg"]))
        print("%d error(s), %d warning(s)" % (errors, len(found) - errors))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
