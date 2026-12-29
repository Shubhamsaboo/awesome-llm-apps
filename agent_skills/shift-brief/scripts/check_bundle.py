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
ENV_REF = re.compile(r"^(?:[A-Za-z_]+\.)*env\.[A-Za-z_]\w*$")  # process.env.API_KEY, import.meta.env.VITE_API_KEY
DOTTED_CALL = re.compile(r"^[A-Za-z_]+(?:\.[A-Za-z_]+)+$")  # os.environ[, os.getenv(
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


def assigns_credential(line, in_code):
    """Does the line give a credential a literal value? `api_key=key` and `token = os.environ[...]` do not."""
    for m in CREDENTIAL.finditer(line):
        name, key_quote, quote, value, call = m.groups()
        if PLACEHOLDER.search(m.group(0)):
            continue
        is_jwt = bool(JWT_LIKE.match(value))
        # A lookup is not the value, wherever it stands: also in a comment or in a code block of a document.
        if not quote and not is_jwt and (ENV_REF.match(value) or call and DOTTED_CALL.match(value)):
            continue
        in_code_expr = bool(in_code) and not _in_comment(line, m.start())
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
        for n, line in enumerate(text.splitlines(), 1):
            if assigns_credential(line, CODE_FILE.search(base)):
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
