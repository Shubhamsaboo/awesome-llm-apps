#!/usr/bin/env python3
"""notary: every number in an agent's report must come with a receipt that checks out.

  notary.py check [--message FILE] [--dir PROJECT] [--transcript JSONL] [--all]
                                                      verify .notary/turn.json (and coverage of FILE)
  notary.py run -- <command>                          run a command and log its real output
  notary.py hook-log                                  PostToolUse hook: log real tool output
  notary.py hook-stop                                 Stop hook: block a reply with unreceipted numbers

Receipt kinds (in .notary/turn.json, {"receipts": [...]}):
  file  {path, quote}       quote must be in the file now, and contain the number
  cmd   {command, quote}    quote must be in the logged real output (.notary/log.jsonl) of that exact
                            command, and no file named in the command may have changed since (receipts expire)
  calc  {expr}              arithmetic over other receipt ids, e.g. "(r2 - r1) * 100"
  user  {quote}             the user said the number; checked against the transcript (--transcript, or the Stop
                            hook); without one it is reported as unchecked, never as ok
  na    {why}               value "N/A": not measured. Never write 0 for this.
Standard library only. Hooks fail open: an exception never blocks the user.
"""
import ast, json, math, os, re, sys, time

DIRNAME = ".notary"
LOG_CAP = 20 * 1024 * 1024
# Only the exact footer line is skipped; any other line starting with 🧾 or "Receipts:" is checked like prose.
FOOTER = re.compile(r"^\s*🧾\s*\d+/\d+ receipts check out(?:, \d+ unchecked)?(?:; \d+ numbers uncovered)?(?:\s*\([^()\d]*\))?[.!]?\s*$")

# ---------- numbers ----------

CJK = r"[\u3005-\u30ff\u3400-\u9fff\uac00-\ud7a3\uf900-\ufaff]"  # Chinese, Japanese, Korean
MYRIAD = r"[十百千万億兆萬亿십백천만억조]"  # 1万2500 is 12500: neither part is a number of its own, so 2500 is not read
# Such text has no spaces around numbers, so read it as if it had. "-" is then a minus ("为-0.31"), except before a
# year ("-2024年", "报告-2024.pdf"). plain() has already marked the ranges.
TOUCH = re.compile(rf"(?<={CJK})(?<!\d{MYRIAD})(?=[0-9A-Za-z−]|(?!-(?:19|20)\d\d(?: ?年|\.[A-Za-z]))-\d)|(?<=[0-9A-Za-z%])(?={CJK})")
URL = re.compile(r"https?://\S+")
FILE_LINE = re.compile(r"\b[\w./\\-]+\.\w+:\d+(?:-\d+)?\b")  # file.py:42
DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?)?\b")
TIME = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b")
VERSION = re.compile(r"\bv?\d+\.\d+\.\d+[\w.-]*\b")  # x.y.z
STRIP = [
    URL,
    TOUCH,
    FILE_LINE, DATE, TIME, VERSION,
    re.compile(r"\bv\d+(?:\.\d+)?\b", re.I),         # v2, v0.1
]
REF = r"(?:\b(?:step|phase|option|section|rule|round|part|figure|fig\.|table|line|lines|issue|pr)\s*|#)\d+"
STRIP_PROSE_BEFORE = [  # code blocks, inline code, and Markdown link targets before URLs/file:line
    re.compile(r"```.*?```", re.S),                 # code blocks
    re.compile(r"`[^`\n]*`"),                        # inline code
    re.compile(r"\]\([^)]*\)"),                      # markdown link targets
    URL,
    re.compile(REF + r"(?=\.\d+(?![A-Za-z0-9_]|\.\d|\s?%)|\s*/\s*\d)", re.I),  # Section 3.2, part 1/2; before TOUCH, so not 当前Step 3.14
]
STRIP_PROSE_AFTER = [  # not in a quote: "step 1200 loss 0.31" is a line of a log there; runs after URLs/file:line
    re.compile(r"^\s*(?:#+\s*)?\d+[.)]\s", re.M),    # list markers, numbered headings
    re.compile(REF + r"\b(?!\.\d|,\d{3}|\s?%|\s*/\s*\d)", re.I),  # Step 120, but not Step 100% or Step 84.7
    re.compile(r"第 ?\d+(?:\.\d+)+ ?(?=[节章条])|[如见見][图表図] ?\d+(?:\.\d+)*(?![\d.]*\s?[%A-Za-z\d])"),  # 第3.2节, 如图3.2
    re.compile(r"第 ?\d+(?: ?[-–~至到、] ?\d+)* ?(?=[行步章节条项页轮阶部回号])"),  # 第120行, 第120-140行, but not 第 84.7% or 第 500 名
]
# Unit suffixes are read but not converted: 66.4s and 66.4ms both have the value 66.4.
UNIT = r"(?:ms|min|s|h|GiB|MiB|KiB|TB|GB|MB|KB|x|k|K|M)"
NUM = re.compile(r"(?<![\w.])([-+−]?)(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?(?:[eE]([-+]?\d+))?(?:(\s?%)|(" + UNIT + r"))?(?:\s*/\s*(\d+)(?![\d.]))?(?![\w])")


def plain(text):
    """Full-width % and minus signs as ASCII ones, and "~" for the dash of a range, where the unit repeats ("120秒-140秒",
    but not "3月利润-500元"). The length stays the same. Not for commands or paths."""
    text = re.sub(rf"－(?=\d)|(?<={CJK})–(?=\d)|(?<![\w%])–(?=[\d.,]+[%A-Za-z]*{CJK})", "-", text.replace("％", "%"))
    text = re.sub(rf"(?<=\d{MYRIAD}) (?=\d{{1,4}}{CJK})", "_", text)
    return re.sub(rf"(\d ?({CJK}{{1,4}}))-(?=[\d.,]+ ?\2)", r"\1~", text)


def numbers(text, strong_only=False, quote=False):
    """Claim-like numbers in prose, or the numbers in a quote: [(raw, value, is_pct, decimals)]."""
    if not quote:
        text = "\n".join(l for l in text.splitlines() if not FOOTER.match(l))
    text = plain(text)
    for rx in STRIP if quote else STRIP_PROSE_BEFORE + STRIP + STRIP_PROSE_AFTER:
        text = rx.sub(" ", text)
    out = []
    for m in NUM.finditer(text):
        sign, whole, frac, exp, pct, unit, denom = m.groups()
        raw = m.group(0).strip()
        if denom:  # 47/50 counts as one number
            out.append((raw, None, False, 0))
            continue
        v = float(whole.replace(",", "") + (frac or "") + (f"e{exp}" if exp else ""))
        if sign in "-−" and sign:
            v = -v
        if 1900 <= v <= 2100 and not (quote or frac or pct or exp or unit or "," in whole):
            continue  # bare years
        # ponytail: integers 1-99 ("3 files", "step 2") are too often not claims; --all checks them too
        strong = bool(frac or exp or pct or unit or "," in whole or abs(v) >= 100 or v == 0)
        if strong_only and not strong:
            continue
        out.append((raw, v, bool(pct), (len(frac) - 1 if frac else 0) - (int(exp) if exp else 0)))
    return out


def parse_value(s):
    """'84.7%' -> (84.7, True, 1); '47/50' -> (0.94, False, None); 'N/A' -> None."""
    s = str(s).strip().replace("−", "-")
    if s.upper() in ("N/A", "NA", "UNKNOWN"):
        return None
    m = re.fullmatch(r"([-+]?[\d,]+)\s*/\s*(\d+)", s)
    if m:
        return (int(m.group(1).replace(",", "")) / int(m.group(2)), False, None)
    m = re.fullmatch(r"([-+]?[\d,]*\.?\d+)(?:[eE]([-+]?\d+))?\s*(%)?" + UNIT + "?", s)
    if not m:
        raise ValueError(f"not a number: {s!r}")
    num, exp = m.group(1).replace(",", ""), int(m.group(2) or 0)
    return (float(num) * 10 ** exp, bool(m.group(3)), (len(num.split(".")[1]) if "." in num else 0) - exp)


def consistent(value, source, pct=False, decimals=0):
    """Is the reported value an honest rounding of source (or, for a value written with %, of source x 100)?"""
    tol = 0.5 * 10 ** -decimals + 1e-9
    cands = [source, source * 100] if pct and abs(source) <= 1 else [source]
    return any(abs(c - value) <= tol for c in cands)


def same(raw, value_str):
    a, b = [re.sub(r"(?<=\d)" + UNIT + "$", "", str(x).replace(",", "").replace(" ", "").replace("−", "-")) for x in (raw, value_str)]
    return a.lstrip("+") == b.lstrip("+")

# ---------- verification ----------


def norm(s):
    return re.sub(r"\s+", " ", s).strip()


def logged_outputs(d):
    """[{output, ts, command}] for every logged tool call, oldest first."""
    out = []
    for name in ("log.1.jsonl", "log.jsonl"):
        p = os.path.join(d, DIRNAME, name)
        if os.path.exists(p):
            with open(p, encoding="utf-8", errors="replace") as f:
                for line in f:
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    inp = row.get("input")
                    cmd = inp.get("command", "") if isinstance(inp, dict) else ""
                    out.append({"output": norm(row.get("output", "")), "ts": row.get("ts", 0), "command": cmd or ""})
    return out


def changed_since(d, command, ts):
    """Files the command names (as arguments) that were modified after its output was logged."""
    changed = []
    for tok in re.findall(r"""[^\s'"|;&<>]+""", command):
        p = tok if os.path.isabs(tok) else os.path.join(d, tok)
        if not os.path.exists(p) or os.path.abspath(p) == os.path.abspath(d):
            continue
        files = [p] if os.path.isfile(p) else [os.path.join(r, f) for r, _, fs in os.walk(p) for f in fs][:500]
        if any(os.path.getmtime(f) > ts for f in files if DIRNAME not in f):
            changed.append(tok)
    return changed


def user_text(transcript):
    if not transcript or not os.path.exists(transcript):
        return None
    chunks = []
    with open(transcript, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("type") == "user":
                c = (e.get("message") or {}).get("content")
                chunks.append(c if isinstance(c, str) else " ".join(x.get("text", "") for x in c or [] if isinstance(x, dict)))
    return norm(" ".join(chunks))


def whole_quotes(quote, text):
    """The quote as it stands in text, with the rest of a number/date/fraction it cuts."""
    q, text, found = norm(quote).replace("％", "%"), text.replace("％", "%"), set()
    if not q:
        return found
    if re.search(r"\d(?:\.\d+)?[eE][-+]?$", q):
        tail = r"[-+]?\d+(?:\s?%)?"
    elif re.search(r"\d\s*/\s*$", q):
        tail = r"\d+"
    elif re.search(r"\d[.,]?$", q):
        tail = (
            r"(?:\d*(?:,\d{3})*)(?:\.\d+)?(?:[eE][-+]?\d+)?"
            r"(?:-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?)?|:\d{2}(?::\d{2})?|\s*/\s*\d+|\s?%)?"
        )
    else:
        tail = ""
    head_rx = (
        r"(?:\d{4}-\d{2}-|\d{4}-"
        r"|[A-Za-z_]\w*\d\.?\d*"  # abc120
        r"|(?<![\w.])[-+−]?\d+\s*/\s*\d*"
        r"|(?<![\w.])[-+−]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?[eE][-+]?\d*"
        r"|(?<![\w.])[-+−]?[\d,]+\.?[\d,]*"
        r"|(?<![\w.])[-+−])$"
    )
    for m in re.finditer(re.escape(q) + tail, text):
        lo = max(0, m.start() - 32)
        near, at = plain(text[lo:m.end() + 8]), m.start() - lo
        end, touch = m.end() - lo, [t.start() for t in TOUCH.finditer(near)]
        spaced, whole = TOUCH.sub(" ", near), near[at:end]
        at, end = at + sum(t <= at for t in touch), end + sum(t < end for t in touch)
        before, head = spaced[:at], None
        if re.match(r"[,.\d]|[eE][-+]?\d", q) or re.match(r"[-+]\d", q) and re.search(r"\d[eE]$", before):
            head = re.search(head_rx, before)
        elif q.startswith("/"):
            head = re.search(r"(?<![\w.])[-+−]?\d+ ?$", before)
        head = head.group() if head else ""
        cut = re.match(r"\d", q) and re.search(r"\d$", before)
        for rx in (DATE, VERSION, TIME, FILE_LINE) if cut else (DATE, VERSION):  # 2026-10-2|7 or 2.1.|345
            for t in rx.finditer(spaced):
                if t.start() < at < t.end() and (rx is not VERSION or re.fullmatch(r"v?[\d.]+", spaced[t.start():at])):
                    head = max(head, spaced[t.start():at], key=len)
                if t.start() < end < t.end():
                    whole += spaced[end:t.end()]
                    end = t.end()
        if re.search(r"(?:\d\.?|[eE][-+]?)$", head.rstrip() if q[0] == "/" else head) and not any(n.start() < len(head) < n.end() for n in NUM.finditer(head + TOUCH.sub(" ", whole))):
            head, whole = "", re.sub(r"^[-+A-Za-z0-9_.,]+", "", whole)  # the number it cuts cannot be read
        found.add(head + whole)
    return found


def quote_supports(quote, value, raw):
    v, pct, dec = value
    if dec is None:  # fraction: numerator and denominator must both appear
        a, b = [x.strip().replace(",", "") for x in str(raw).split("/")]
        toks = re.findall(r"\d+", quote.replace(",", ""))
        return a.lstrip("+-") in toks and b in toks
    # 0.847 may be written 84.7%, but 0.5% is not 50%
    return any(n[1] is not None and consistent(v, n[1], pct and not n[2], dec) for n in numbers(quote, quote=True))


def mismatch(r, val, text):
    """Why the receipt's quote, as it stands in text, does not back its value; "" if it does."""
    quotes = whole_quotes(r["quote"], text)
    if any(quote_supports(q, val, r["value"]) for q in quotes):
        return ""
    cut = "" if norm(r["quote"]) in quotes else f"; the source reads {min(quotes, default='')!r}"
    return f"{r['value']} is not a rounding of any number in the quote{cut}"


def calc_names(expr):
    """Receipt ids used in a calc ("1e6" is a number, not a name)."""
    return sorted({n.id for n in ast.walk(ast.parse(expr, mode="eval")) if isinstance(n, ast.Name)})


def safe_eval(expr, env):
    node = ast.parse(expr, mode="eval")
    ok = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant, ast.Name, ast.Load,
          ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.USub, ast.UAdd)
    for n in ast.walk(node):
        if not isinstance(n, ok):
            raise ValueError(f"not allowed in calc: {type(n).__name__}")
        if isinstance(n, ast.Constant):
            if isinstance(n.value, bool) or not isinstance(n.value, (int, float)):
                raise ValueError(f"not a number in calc: {n.value!r}")
            n.value = float(n.value)  # float powers overflow at once; int powers like 9**9**9 would run for hours
    return eval(compile(node, "<calc>", "eval"), {"__builtins__": {}}, env)


def verify(receipts, d, transcript=None):
    """Returns {id: (ok, reason)}."""
    res, logs, utext = {}, None, None
    byid = {r.get("id"): r for r in receipts}
    for r in receipts:
        rid, kind = r.get("id", "?"), r.get("kind")
        try:
            val = parse_value(r.get("value", ""))
            if kind == "na":
                res[rid] = (val is None and bool(r.get("why")), "" if val is None else "na receipt must have value N/A")
                if val is None and not r.get("why"):
                    res[rid] = (False, "na receipt needs a why")
                continue
            if val is None:
                res[rid] = (False, "value N/A needs kind na")
                continue
            if kind == "file":
                p = os.path.join(d, r["path"])
                if not os.path.exists(p):
                    res[rid] = (False, f"file not found: {r['path']}")
                    continue
                body = norm(open(p, encoding="utf-8", errors="replace").read())
                if norm(r["quote"]) not in body:
                    res[rid] = (False, f"quote not in {r['path']} (changed, or never there)")
                else:
                    why = mismatch(r, val, body)
                    res[rid] = (not why, why)
            elif kind == "cmd":
                logs = logs if logs is not None else logged_outputs(d)
                found = [row for row in logs if norm(r["quote"]) in row["output"]]
                hits = [row for row in found if norm(row["command"]) == norm(r["command"])]
                good = [row for row in hits if not mismatch(r, val, row["output"])]
                stale = changed_since(d, good[-1]["command"], good[-1]["ts"]) if good else []
                if not hits:
                    res[rid] = (False, "quote not found in any logged tool output" if not found else
                                f"quote is only in the output of a different command: {found[-1]['command'][:80]}")
                elif not good:
                    res[rid] = (False, mismatch(r, val, hits[-1]["output"]))
                elif stale:
                    res[rid] = (False, f"expired: {', '.join(stale)} changed after this output was produced; re-run it")
                else:
                    res[rid] = (True, "")
            elif kind == "calc":
                env = {}
                for name in calc_names(r["expr"]):
                    ref = byid.get(name)
                    if not ref:
                        raise ValueError(f"unknown receipt {name}")
                    pv = parse_value(ref.get("value"))
                    if pv is None:
                        raise ValueError(f"{name} is N/A; a calc on an unmeasured value is N/A too")
                    env[name] = pv[0]
                got = safe_eval(r["expr"], env)
                if not env:
                    raise ValueError(f"no receipt id in {r['expr']!r}")
                dec = val[2] if val[2] is not None else 6
                ok = abs(got - val[0]) <= 0.5 * 10 ** -dec + 1e-9
                res[rid] = (ok, "" if ok else f"{r['expr']} = {got:.6g}, not {r['value']}")
            elif kind == "user":
                utext = utext if utext is not None else user_text(transcript)
                if utext is None:
                    res[rid] = (None, "unchecked: no transcript (pass --transcript; the Stop hook checks it)")
                elif norm(r["quote"]) not in utext:
                    res[rid] = (False, "quote not in any user message")
                else:
                    why = mismatch(r, val, utext)
                    res[rid] = (not why, why)
            else:
                res[rid] = (False, f"unknown kind {kind!r}")
        except (KeyError, TypeError, ValueError, ZeroDivisionError, OverflowError, SyntaxError) as e:
            res[rid] = (False, f"{type(e).__name__}: {e}")
    # a calc is only as good as the receipts it relies on, in whatever order they are listed
    todo = {r["id"]: calc_names(r["expr"]) for r in receipts if r.get("kind") == "calc" and res[r["id"]][0]}
    while todo:
        rid = next((i for i, names in todo.items() if not todo.keys() & set(names)), None)
        if rid is None:
            res.update({i: (False, f"calc goes in a circle: {', '.join(todo)}") for i in todo})
            break
        state = {res[name][0]: name for name in todo.pop(rid)}
        if False in state:
            res[rid] = (False, f"depends on failed {state[False]}")
        elif None in state:
            res[rid] = (None, f"unchecked: depends on {state[None]}")
    return res


def coverage(message, receipts, strong_only=False):
    """Numbers in the message with no receipt carrying that exact value."""
    vals = [str(r.get("value", "")) for r in receipts]
    return [raw for raw, *_ in numbers(message, strong_only) if not any(same(raw, v) for v in vals)]


def load(d):
    p = os.path.join(d, DIRNAME, "turn.json")
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8") as f:
        data = json.load(f)
    rs = data.get("receipts") if isinstance(data, dict) else None
    if not isinstance(rs, list) or not all(isinstance(r, dict) for r in rs):
        raise ValueError('expected {"receipts": [{...}, ...]}')
    ids = [r.get("id") for r in rs]
    if not all(isinstance(i, str) and i.strip() for i in ids):
        raise ValueError("every receipt needs a non-empty string id")
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        raise ValueError("duplicate receipt id: " + ", ".join(dup))
    return rs


def report(message, d, transcript=None, strong_only=False):
    try:
        rs = load(d)
    except ValueError as e:  # a broken turn.json is a BAD line, not a traceback
        return [], {}, {"turn.json": f"malformed .notary/turn.json: {e}"}, coverage(message, [], strong_only) if message else []
    res = verify(rs, d, transcript)
    bad = {k: v[1] for k, v in res.items() if v[0] is False}
    uncovered = coverage(message, rs, strong_only) if message else []
    return rs, res, bad, uncovered


def explain(bad, uncovered, rs):
    lines = []
    if uncovered:
        zeros = [u for u in uncovered if re.fullmatch(r"[-+]?0+(\.0+)?%?", u)]
        lines.append("Numbers with no receipt: " + ", ".join(dict.fromkeys(uncovered)))
        if zeros:
            lines.append("A bare 0 is a measurement. If it was not measured, write N/A and add an `na` receipt.")
    byid = {r.get("id"): r for r in rs}
    for rid, why in bad.items():
        lines.append(f"Receipt {rid} ({byid.get(rid, {}).get('value', '?')}): {why}")
    return "\n".join(lines)

# ---------- entry points ----------


def project_dir(inp=None):
    return (inp or {}).get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()


def hook_log():
    inp = json.load(sys.stdin)
    resp = inp.get("tool_response")
    if isinstance(resp, dict) and ("stdout" in resp or "stderr" in resp):
        text = (resp.get("stdout") or "") + "\n" + (resp.get("stderr") or "")
    else:
        text = resp if isinstance(resp, str) else json.dumps(resp, ensure_ascii=False)
    append_log(project_dir(inp), inp.get("tool_name"), inp.get("tool_input"), text, inp.get("tool_use_id"))


def append_log(project, tool, tool_input, text, tool_use_id=None):
    d = os.path.join(project, DIRNAME)
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, "log.jsonl")
    if os.path.exists(p) and os.path.getsize(p) > LOG_CAP:
        os.replace(p, os.path.join(d, "log.1.jsonl"))
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": time.time(), "id": tool_use_id, "tool": tool,
                            "input": tool_input, "output": text[:200_000]}, ensure_ascii=False) + "\n")


def cli_run(argv):
    """notary.py run -- <command>: run it, show its output, log it. For installs without the hooks."""
    import subprocess
    argv = argv[1:] if argv[:1] == ["--"] else argv
    if not argv:
        print("usage: notary.py run -- <command>", file=sys.stderr)
        return 2
    cmd = argv[0] if len(argv) == 1 else subprocess.list2cmdline(argv) if os.name == "nt" else __import__("shlex").join(argv)
    p = subprocess.run(cmd, shell=True, capture_output=True, text=True, encoding="utf-8", errors="replace")
    sys.stdout.write(p.stdout)
    sys.stderr.write(p.stderr)
    append_log(os.getcwd(), "notary-run", {"command": cmd}, p.stdout + "\n" + p.stderr)
    return p.returncode


def last_reply(transcript):
    """Older Claude Code versions send no last_assistant_message: take the last assistant text."""
    text = ""
    if transcript and os.path.exists(transcript):
        with open(transcript, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("type") == "assistant":
                    c = (e.get("message") or {}).get("content") or []
                    t = c if isinstance(c, str) else "".join(x.get("text", "") for x in c if isinstance(x, dict))
                    if t.strip():
                        text = t
    return text


def hook_stop():
    inp = json.load(sys.stdin)
    d = project_dir(inp)
    if os.environ.get("NOTARY", "").lower() == "off" or os.path.exists(os.path.join(d, DIRNAME, "off")):
        return
    if inp.get("stop_hook_active"):
        return  # one push per turn; never loop
    msg = inp.get("last_assistant_message") or last_reply(inp.get("transcript_path"))
    if not numbers(msg, strong_only=True):
        return
    rs, res, bad, uncovered = report(msg, d, inp.get("transcript_path"), strong_only=True)
    if bad or uncovered:
        print(json.dumps({"decision": "block", "reason":
              "notary: this reply states numbers that are not backed by a checked receipt.\n"
              + explain(bad, uncovered, rs)
              + "\nFix: add receipts to .notary/turn.json (see the notary skill), replace unmeasured values "
                "with N/A, or drop the number. Then restate the reply."}))


def cli_check(argv):
    import argparse
    ap = argparse.ArgumentParser(prog="notary.py check")
    ap.add_argument("--message")
    ap.add_argument("--dir", default=os.getcwd())
    ap.add_argument("--transcript")
    ap.add_argument("--all", action="store_true", help="also require receipts for integers 1-99")
    a = ap.parse_args(argv)
    msg = open(a.message, encoding="utf-8").read() if a.message else ""
    rs, res, bad, uncovered = report(msg, a.dir, a.transcript, strong_only=not a.all)
    tag = {True: "ok ", False: "BAD", None: "?? "}
    for r in rs:
        ok, why = res.get(r.get("id"), (False, "?"))
        src = r.get("path") or r.get("command") or r.get("expr") or r.get("why") or r.get("quote", "")
        print(f"{tag[ok]} {str(r.get('id', '?')):>4} {str(r.get('value')):>10}  {str(r.get('kind', '?')):<4} {str(src)[:60]}"
              + (f"  <- {why}" if why else ""))
    for k in bad.keys() - {r.get("id") for r in rs}:
        print(f"BAD {k}  <- {bad[k]}")
    if uncovered:
        print("no receipt: " + ", ".join(dict.fromkeys(uncovered)))
    n, unchecked = len(rs), sum(v[0] is None for v in res.values())
    print(f"🧾 {n - len(bad) - unchecked}/{n} receipts check out" + (f", {unchecked} unchecked" if unchecked else "")
          + (f"; {len(uncovered)} numbers uncovered" if msg else ""))
    return 1 if bad or uncovered else 0


def main():
    cmd, rest = (sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else ("check", [])
    if cmd in ("hook-log", "hook-stop"):
        try:
            (hook_log if cmd == "hook-log" else hook_stop)()
        except Exception as e:  # fail open
            print(f"notary hook error: {e}", file=sys.stderr)
        return 0
    if cmd == "run":
        return cli_run(rest)
    return cli_check(rest)


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    sys.exit(main())
