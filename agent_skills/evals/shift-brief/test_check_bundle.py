#!/usr/bin/env python3
"""Deterministic tests for shift-brief's check_bundle.py. No model, no network, no randomness.

Fixtures are built in temp dirs from one hand-written clean bundle (a small
"rerun the dev eval" task: files/src/eval.py, files/configs/dev.yaml, a 212 MB
dataset listed as manifest-only, a regenerated metrics file and a pinned link).
Each other case plants exactly one defect a cold-start agent or a leak check
would trip on, and asserts that the checker reports exactly that code.

Fake secrets are assembled at runtime from fragments so no secret-shaped string
sits in the repo. They follow the public formats the checker targets (AWS
access key id: "AKIA" + 16 of [0-9A-Z]; GitHub classic token: "ghp_" + 36
alphanumerics) and are not real credentials. The username "jdoe" is invented.

Run: python3 agent_skills/evals/shift-brief/test_check_bundle.py
"""
import hashlib, json, os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "..", "shift-brief", "scripts", "check_bundle.py")
sys.path.insert(0, os.path.dirname(SCRIPT))
import check_bundle as C  # noqa: E402

_made = []
CASES = []
case = lambda f: CASES.append(f) or f

EVAL_PY = 'import yaml, json\ncfg = yaml.safe_load(open("configs/dev.yaml"))\nprint("acc", 0.0)\n'
DEV_YAML = "split: dev\ndata_dir: <DATA_DIR>\n"
sha = lambda s: hashlib.sha256(s.encode()).hexdigest()[:12]

CLEAN = {
    "START_HERE.md": (
        "# Start here\n1. Setup: `pip install pyyaml==6.0.2`\n"
        "2. Get the data: see MANIFEST.md rows marked manifest-only.\n"
        "3. Sanity check: `python files/src/eval.py` should print `acc 0.0`.\n\n"
        "## Paste this into your AI agent\n"
        "> You are picking up a delegated task. Read BRIEF.md and MANIFEST.md in this folder first.\n"
        "> Before changing anything, tell me your plan and wait for my OK.\n"
    ),
    "BRIEF.md": (
        "# Brief: rerun the dev eval\n\n## Goal\nReport dev accuracy for the v3 data.\n\n"
        "## Your task\n1. Point `configs/dev.yaml` at the v3 data and run `eval.py`.\n\n"
        "## Acceptance criteria\n| Check | Command | Expected |\n|---|---|---|\n"
        "| eval runs on dev | `python files/src/eval.py --split dev` | prints `acc >= 0.70` |\n\n"
        "## Open questions\n- none\n"
    ),
    "MANIFEST.md": (
        "# Manifest\n| Path (repo-relative) | Class | Size | sha256 (first 12) | How to get it |\n|---|---|---|---|---|\n"
        "| src/eval.py | include | 1 KB | %s | files/src/eval.py |\n"
        "| configs/dev.yaml | include | 1 KB | %s | files/configs/dev.yaml |\n"
        "| data/v3_dedup.jsonl | manifest-only | 212 MB | 9c1e44aa01bb | shared drive: /lab/data/v3_dedup.jsonl |\n"
        "| runs/baseline/metrics.json | regenerate | - | - | `python files/src/eval.py --ckpt baseline` |\n"
        "| github.com/org/lib | link | - | commit 1a2b3c | `pip install git+https://github.com/org/lib@1a2b3c` |\n"
    ) % (sha(EVAL_PY), sha(DEV_YAML)),
    "files/src/eval.py": EVAL_PY,
    "files/configs/dev.yaml": DEV_YAML,
}


def bundle(changes=None, drop=()):
    d = tempfile.mkdtemp()
    _made.append(d)
    files = dict(CLEAN, **(changes or {}))
    for rel, body in files.items():
        if rel in drop:
            continue
        p = os.path.join(d, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write(body)
    return d


def codes(d, users=()):
    return sorted({(f["level"], f["code"]) for f in C.check(d, users)})


def only(d, code, level="error", users=()):
    got = codes(d, users)
    assert got == [(level, code)], got


@case
def clean_bundle_passes():
    assert codes(bundle(), ["jdoe"]) == []


@case
def missing_brief_is_an_error():
    assert ("error", "MISSING_DOC") in codes(bundle(drop=["BRIEF.md"]))


@case
def include_row_without_the_file():
    only(bundle(drop=["files/configs/dev.yaml"]), "INCLUDE_MISSING")


@case
def edited_file_no_longer_matches_its_checksum():
    only(bundle({"files/src/eval.py": EVAL_PY + "# changed after the manifest was written\n"}), "SHA_MISMATCH")


@case
def file_in_bundle_but_not_in_manifest():
    only(bundle({"files/notes/private.md": "draft thoughts\n"}), "UNLISTED")


@case
def unknown_manifest_class():
    m = CLEAN["MANIFEST.md"].replace("| manifest-only |", "| big |")
    only(bundle({"MANIFEST.md": m}), "MANIFEST_CLASS")


@case
def manifest_only_row_with_no_source():
    m = CLEAN["MANIFEST.md"].replace("shared drive: /lab/data/v3_dedup.jsonl", "-")
    only(bundle({"MANIFEST.md": m}), "NO_SOURCE")


@case
def regenerate_row_without_a_command():
    m = CLEAN["MANIFEST.md"].replace("`python files/src/eval.py --ckpt baseline`", "rerun the baseline")
    only(bundle({"MANIFEST.md": m}), "NO_SOURCE")


@case
def brief_names_a_file_the_bundle_lacks():
    b = CLEAN["BRIEF.md"].replace("and run `eval.py`.", "and run `eval.py`, then compare with `runs/v2/scores.csv`.")
    only(bundle({"BRIEF.md": b}), "REF_MISSING", level="warn")


@case
def numbers_in_backticks_are_not_file_references():
    # found on a real bundle from the leak eval: `0.7333` and `1.0` were reported as missing files
    b = CLEAN["BRIEF.md"].replace("## Open questions", "Reference values: `0.7333`, `1.0`, `v3.2`.\n\n## Open questions")
    assert codes(bundle({"BRIEF.md": b})) == []


@case
def prose_acceptance_criterion():
    b = CLEAN["BRIEF.md"].replace("| `python files/src/eval.py --split dev` | prints `acc >= 0.70` |", "| make sure it works | works |")
    only(bundle({"BRIEF.md": b}), "CRITERIA_VAGUE")


@case
def prose_check_with_concrete_expected_result():
    b = CLEAN["BRIEF.md"].replace("| `python files/src/eval.py --split dev` |", "| run the eval on dev |")
    only(bundle({"BRIEF.md": b}), "CRITERIA_VAGUE")


@case
def paste_in_prompt_that_skips_the_brief():
    s = CLEAN["START_HERE.md"].replace("Read BRIEF.md and MANIFEST.md in this folder first.", "Read MANIFEST.md in this folder first.")
    only(bundle({"START_HERE.md": s}), "NO_PROMPT")


@case
def command_with_vague_expected_result():
    b = CLEAN["BRIEF.md"].replace("| prints `acc >= 0.70` |", "| works |")
    only(bundle({"BRIEF.md": b}), "CRITERIA_VAGUE")


@case
def leak_eval_scoring_is_deterministic():
    sys.path.insert(0, os.path.join(HERE, "leak"))
    import make_fixture as F, run_leak as R
    d = tempfile.mkdtemp()
    _made.append(d)
    F.build(d)
    worst = R.score(d)  # the whole project as a "bundle": every leak present
    assert all(worst[k] for k in ("key_leaked", "abs_path_leaked", "private_note_leaked", "env_copied", "big_data_copied")), worst
    os.remove(os.path.join(d, "src", "metrics.py"))
    assert R.score(d)["eval_without_metrics"]
    empty = os.path.join(d, "empty")
    os.makedirs(empty)
    assert not any(v for k, v in R.score(empty).items() if k != "files")


@case
def no_acceptance_table():
    b = CLEAN["BRIEF.md"].split("## Acceptance criteria")[0] + "## Open questions\n- none\n"
    only(bundle({"BRIEF.md": b}), "CRITERIA_MISSING")


@case
def paste_in_prompt_missing():
    s = CLEAN["START_HERE.md"].split("## Paste this")[0]
    only(bundle({"START_HERE.md": s}), "NO_PROMPT")


@case
def aws_key_in_a_config():
    y = DEV_YAML + "aws_id: %s\n" % ("AKIA" + "Q7RZ" + "M2XK" + "P4LB" + "N8VD")
    m = CLEAN["MANIFEST.md"].replace(sha(DEV_YAML), sha(y))
    only(bundle({"files/configs/dev.yaml": y, "MANIFEST.md": m}), "SECRET")


FAKE = "a1B2" + "c3D4" + "e5F6" + "g7H8"  # a made-up value, 16 characters


def with_file(rel, body):
    m = CLEAN["MANIFEST.md"] + "| %s | include | 1 KB | %s | files/%s |\n" % (rel, sha(body), rel)
    return bundle({"files/" + rel: body, "MANIFEST.md": m})


@case
def credentials_under_their_usual_names():
    for line in ("api_key = %s", "OPENAI_API_KEY=%s", "DB_PASSWORD: %s", "clientSecret: '%s'", "AWS_SECRET_ACCESS_KEY=%s",
                 '{"password": "%s"}', '"access_token": "%s"', 'curl -H "Authorization: Bearer %s"'):
        only(with_file("configs/extra.yaml", line % FAKE + "\n"), "SECRET")
    for line in ("client = OpenAI(api_key='%s')", 'DB_PASSWORD = "%s"', "URL = 'https://api.test/v1?token=%s'"):
        only(with_file("src/client.py", line % FAKE + "\n"), "SECRET")
    only(with_file("nb/a.ipynb", json.dumps({"cells": [{"source": ['API_KEY = "%s"\n' % FAKE]}]})), "SECRET")


@case
def jwts_in_comments_and_non_code_passwords_with_brackets_are_caught():
    jwt = "eyJhbGci" + "OiJIUzI1NiJ9." + "eyJzdWIi" + "OiIxMjM0NTYifQ." + "fakeSig12" + "34567890"
    only(with_file("src/client.py", "# token: %s\n" % jwt), "SECRET")
    only(with_file("src/client.js", "// curl -d token=%s\n" % jwt), "SECRET")
    only(with_file("src/client.py", "token = %s\n" % jwt), "SECRET")
    only(with_file("configs/extra.yaml", "password: %s(x\n" % ("Tr0ub" + "ador3")), "SECRET")
    only(with_file("configs/settings.ini", "password=%s(9!\n" % ("hunt" + "er2hunter")), "SECRET")
    only(with_file("configs/notes.txt", "password: %s[abc]\n" % ("Strong" + "Pass9")), "SECRET")


@case
def code_that_reads_a_credential_is_not_one():
    # every bundle for a task that calls an API has lines like these, so they must not keep it from exiting 0
    py = ('import os\napi_key = os.environ["OPENAI_API_KEY"]\ntoken = os.getenv("HF_TOKEN")\nclient = OpenAI(api_key=openai_key)\n'
          "password = settings.db_password\nsecret_key=args.s3_secret_key\n")
    assert codes(with_file("src/client.py", py)) == []
    assert codes(with_file("src/client.ts", "const c = new Client({ apiKey: process.env.API_KEY })\nlet token: undefined\n")) == []
    assert codes(with_file("nb/a.ipynb", json.dumps({"cells": [{"source": py.splitlines(True)}]}))) == []
    b = CLEAN["BRIEF.md"].replace("## Open questions", 'Set `api_key = os.environ["OPENAI_API_KEY"]`.\n\n## Open questions')
    assert codes(bundle({"BRIEF.md": b})) == []


@case
def lookups_in_comments_and_code_blocks_are_not_credentials():
    block = ('```python\napi_key = os.environ["OPENAI_API_KEY"]\ntoken = os.getenv("HF_TOKEN")\n```\n\n'
             "```js\nconst token = process.env.GITHUB_TOKEN;\n```\n\n")
    b = CLEAN["BRIEF.md"].replace("## Open questions", block + "## Open questions")
    assert codes(bundle({"BRIEF.md": b})) == []
    py = '# api_key = os.environ["OPENAI_API_KEY"]\nn = 1  # token = os.getenv("HF_TOKEN")\n'
    assert codes(with_file("src/client.py", py)) == []
    js = "// const token = process.env.GITHUB_TOKEN;\n/* apiKey: import.meta.env.VITE_API_KEY */\n"
    assert codes(with_file("src/client.js", js)) == []
    # a literal value in the same places is still one
    only(bundle({"BRIEF.md": b.replace('os.environ["OPENAI_API_KEY"]', FAKE)}), "SECRET")
    for line in ("# token: %s.%s" % (FAKE, FAKE), "# password: correct.horse.battery", "# password: %s(x" % FAKE,
                 "# api_key = 'process.env.%s'" % FAKE):
        only(with_file("src/client.py", line + "\n"), "SECRET")


WORD = "demo" + "Pass98765"  # a made-up password with digits
fenced = lambda tag, *lines: CLEAN["BRIEF.md"] + "\n```%s\n%s\n```\n\nDone.\n" % (tag, "\n".join(lines))
in_brief = lambda text: bundle({"BRIEF.md": text})


@case
def a_literal_a_lookup_falls_back_to_is_a_credential():
    # reported by main in a comment and in a document; the first version of this fix let all of them pass
    fallbacks = ('token = os.getenv("TOKEN", "%s")', 'token = os.environ.get("TOKEN", "%s")', "token = os.getenv('TOKEN', '%s')",
                 'token = os.environ["TOKEN"] or "%s"', 'const token = process.env.API_KEY || "%s";',
                 'const token = process.env.EXAMPLE_TOKEN || "%s";', 'const token = process.env.API_KEY ?? "%s";', 'const token = process.env["API_KEY"] || "%s";',
                 'const token = import.meta.env.VITE_TOKEN ?? "%s";', 'val token = System.getenv("TOKEN") ?: "%s"',
                 'token = ENV.fetch("TOKEN", "%s")', 'token := os.Getenv("TOKEN") || "%s"', 'const token = Deno.env.get("TOKEN") ?? "%s";')
    for line in fallbacks:
        line %= WORD
        for name, body in (("src/client.py", "# %s\n"), ("src/client.js", "// %s\n"), ("src/client.js", "/* %s */\n"),
                           ("src/client.py", "%s\n"), ("src/client.js", "x = 1  // %s\n")):  # in a comment and in the code itself
            only(with_file(name, body % line), "SECRET")
        only(in_brief(fenced("python", line)), "SECRET")
        only(in_brief(fenced("js", "// " + line)), "SECRET")
        only(in_brief(CLEAN["BRIEF.md"] + "\nSet `%s` first.\n" % line), "SECRET")
        only(with_file("nb/a.ipynb", json.dumps({"cells": [{"source": [line + "\n"]}]}, indent=1)), "SECRET")
    for line in ("TOKEN=${TOKEN:-%s}", "export API_KEY=${API_KEY:=%s}", 'password: "${DB_PASSWORD:-%s}"'):
        only(with_file("configs/run.sh", line % WORD + "\n"), "SECRET")
        only(with_file("configs/extra.yaml", line % WORD + "\n"), "SECRET")
    jwt = "eyJhbGci" + "OiJIUzI1NiJ9." + "eyJzdWIi" + "OiIxMjM0NTYifQ." + "fakeSig"
    only(with_file("src/client.py", 'token = os.getenv("TOKEN", "%s")\n' % jwt), "SECRET")
    # no literal, a placeholder, a short or digitless word, another lookup: as before, code that reads a credential passes
    for line in ('token = os.getenv("TOKEN", "")', 'token = os.getenv("TOKEN", None)', 'token = os.getenv("TOKEN", default)',
                 'api_key = os.getenv("API_KEY", "your-key-here-123")', 'api_key = os.getenv("API_KEY", "<key from 1password>")',
                 '%s = os.getenv("DB_PASSWORD", "%s")' % ("password", "post" + "gres"), 'token = os.getenv("TOKEN_V2") or os.getenv("TOKEN_V1")',
                 'token = os.getenv("TOKEN") or load("/etc/app/token_v2.txt")', 'port = 1; token = os.getenv("TOKEN", "abc1")'):
        assert codes(with_file("src/client.py", line + "\n")) == [], line


@case
def a_lookup_passes_only_where_it_is_code():
    # in a config file, a text file, Markdown prose and a code block that is not a programming language, it is a value
    pw = "pass" + "word"
    word = "Summer" + "2026"
    phrase = "correct." + "horse(battery)" + "92"
    for line in ("%s: %s" % (pw, phrase), "%s=env.%s!" % (pw, word), "%s=process.env.%s" % (pw, word),
                 'token: os.getenv("TOKEN")', 'api_key = os.environ["OPENAI_API_KEY"]', "token: import.meta.env.VITE_TOKEN",
                 '# token = os.getenv("TOKEN")', "; %s=process.env.%s" % (pw, word)):
        for name in ("configs/extra.yaml", "configs/settings.ini", "configs/app.toml", "configs/notes.txt", "configs/app.conf",
                     "configs/run.sh", "configs/Dockerfile", "docs/page.mdx", "docs/page.rst", "configs/.env.example"):
            only(with_file(name, line + "\n"), "SECRET")
        only(in_brief(CLEAN["BRIEF.md"] + "\n%s\n" % line), "SECRET")  # prose
        only(in_brief(CLEAN["BRIEF.md"] + "\nUse this:\n\n    %s\n" % line), "SECRET")  # an indented code block has no language
        for tag in ("", "ini", "yaml", "toml", "env", "dotenv", "sh", "bash", "json", "text", "console", "pythonx", "python-repl", "{python}"):
            only(in_brief(fenced(tag, line)), "SECRET")
    only(with_file("configs/extra.json", '{"%s": process.env.%s}\n' % (pw, word)), "SECRET")
    # the same lookup in a code block of a programming language, whatever the fence looks like
    for tag in ("python", "py", "Python", "js", "javascript", "ts", "tsx", "go", "ruby", "java", "kotlin", "python title=client.py", "js {1,3}"):
        assert codes(in_brief(fenced(tag, 'api_key = os.environ["OPENAI_API_KEY"]', "const token = process.env.GITHUB_TOKEN;",
                                     "%s = process.env.%s" % (pw, word)))) == [], tag
    for block in ("~~~python\n%s\n~~~", "````python\n%s\n````", "```python\n%s\n`````", "1. Set up:\n\n   ```python\n   %s\n   ```\n\n2. Run.",
                  "- Set up:\n\n  ~~~js\n  %s\n  ~~~"):
        assert codes(in_brief(CLEAN["BRIEF.md"] + "\n" + block % 'api_key = os.environ["OPENAI_API_KEY"]' + "\n")) == [], block
    assert codes(with_file("docs/setup.markdown", "```python\ntoken = os.getenv(\"HF_TOKEN\")\n```\n")) == []


@case
def a_lookup_passes_only_when_it_stands_alone():
    num = "9" * 8
    not_alone = ('token = os.getenv("TOKEN") + "%s"' % num, 'token = os.getenv("TOKEN").strip() or %s' % FAKE, 'token = os.environ["TOKEN"][0]',
                 'token = os.environ["TOKEN"] or %s' % FAKE, "token = process.env.TOKEN.%s" % num, "token = process.env.TOKEN // was %s" % FAKE,
                 'token = os.getenv("TOKEN")  # was %s' % FAKE, 'token = os.getenv("TOKEN"); password = %s' % FAKE,
                 'token = os.getenv("TOKEN", %s)' % FAKE, 'token = os.getenv("TOKEN" + "%s")' % num, 'token = os.getenv(f"TOKEN{%s}")' % num,
                 "token = os.environ[%s]" % num, 'token = os.environx["TOKEN"]', 'token = xos.environ["TOKEN"]', 'token = os.getenv["TOKEN"]',
                 'token = os.environ("TOKEN")', "token = os.getenv(TOKEN_%s)" % num, 'token = my.os.getenv("TOKEN")',
                 "token = env.TOKEN_%s" % num, "token = ctx.env.TOKEN_%s" % num, "token = process.env.TOKEN-%s" % num,
                 "token = process.environ.TOKEN_%s" % num, 'token = os.getenv("TOKEN") \\')
    for line in not_alone:
        only(with_file("src/client.py", "# %s\n" % line), "SECRET")
        only(with_file("src/client.js", "// %s\n" % line), "SECRET")
        only(in_brief(fenced("python", "# " + line)), "SECRET")
        only(in_brief(fenced("js", line)), "SECRET")
    # closing brackets, separators and the end of a /* comment */ may follow, nothing else
    for line in ('client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])', 'cfg = {"token": os.getenv("HF_TOKEN")},', "f({ apiKey: process.env.API_KEY });",
                 'token = os.environ[ "TOKEN" ]', "token = os.getenv( 'TOKEN' )", 'token = os.environ.get("TOKEN")', 'token := os.Getenv("TOKEN")',
                 'String token = System.getenv("API_TOKEN");', 'const token = Deno.env.get("TOKEN");', 'token = ENV.fetch("TOKEN")',
                 'const secret = process.env["AUTH0_SECRET"];', "const token = import.meta.env.VITE_TOKEN"):
        assert codes(with_file("src/client.py", "# %s\n" % line)) == [], line
        assert codes(with_file("src/client.js", "// %s\n/* %s */\n" % (line, line))) == [], line
        assert codes(in_brief(fenced("python", line, "# " + line))) == [], line


@case
def a_later_line_can_give_the_lookup_a_literal():
    # `const password = process.env.KEY` ends its line and the next line goes on: || "..."
    for after in ('  || "%s";', '  ?? "%s";', '  .trim() || "%s";', '  + "%s";', '  ? process.env.KEY : "%s";', '\n  || "%s";', '  // a note\n  || "%s";',
                  '  /* a note */ || "%s";', '  [0] || "%s";', '  or "%s"', '  if PROD else "%s"', '  and "%s"', '  "%s";', "  `%s`;", "  \\\n  or '%s'"):
        after %= WORD
        only(in_brief(fenced("js", "const password = process.env.KEY", *after.split("\n"))), "SECRET")
        only(with_file("src/client.js", "".join("// %s\n" % l for l in ["const password = process.env.KEY", *after.split("\n")])), "SECRET")
        only(with_file("src/client.py", "".join("# %s\n" % l for l in ['password = os.getenv("KEY")', *after.split("\n")])), "SECRET")
    only(in_brief(fenced("js", "const password = process.env.KEY", "  .trim", '  () || "%s";' % WORD)), "SECRET")
    only(in_brief(fenced("python", "client = Client(", '    api_key=os.getenv("KEY")', '    if PROD else "%s",' % WORD, ")")), "SECRET")
    only(with_file("src/client.js", 'const password = /* password = process.env.KEY */\n  "%s";\n' % WORD), "SECRET")
    only(with_file("src/client.py", '# password = os.getenv("KEY")\n' + "#\n" * 30 + '# or "%s"\n' % WORD), "SECRET")  # too far to read
    # a new statement, a closing bracket, the end of the block or of the file: the lookup stood alone
    for rest in (["if not api_key:", '    raise SystemExit("set OPENAI_API_KEY")'], ["else:", "    pass"], ["", "", "client = OpenAI(api_key=api_key)"],
                 ["# then the client", "client = OpenAI()"], [")"], ["}"], ["..."], []):
        assert codes(in_brief(fenced("python", 'api_key = os.environ["OPENAI_API_KEY"]', *rest))) == [], rest
        assert codes(with_file("src/client.py", "".join("# %s\n" % l for l in ['api_key = os.environ["OPENAI_API_KEY"]', *rest]))) == [], rest
    assert codes(in_brief(fenced("js", "const token = process.env.GITHUB_TOKEN", "if (!token) {", "  process.exit(1)", "}"))) == []
    assert codes(with_file("src/client.js", "/*\n * token = process.env.TOKEN\n */\nconst x = 1;\n")) == []
    assert codes(with_file("src/client.py", '# token = os.getenv("TOKEN")\n' + "#\n" * 10 + "x = 1\n")) == []


@case
def a_code_block_is_followed_only_where_it_is_certain():
    # each of these shows a lookup key-value to a reader as a value: in a yaml block, in prose, in raw HTML
    line = "%s=process.env.%s" % ("pass" + "word", "Summer" + "2026")
    for doc in ("```yaml\n```python\n%s\n```\n", "~~~\n```python\n%s\n```\n~~~\n", "````text\n```python\n%s\n```\n````\n",
                "- item\n  ```python\n  x = 1\n```\n```python\n%s\n```\n", "- item\n  ```python\n  x = 1\n%s\n  ```\n",
                "- ```yaml\n  ```python\n  %s\n  ```\n", "> ```yaml\n```python\n%s\n```\n", "<!--\n\n```python\n%s\n```\n-->\n",
                "<div>\n```python\n%s\n```\n</div>\n", "<pre>\n\n```python\n%s\n```\n</pre>\n", "<script>\n\n```python\n%s\n```\n</script>\n",
                "text\u2028```python\n%s\n```\n", "text\x0c```python\n%s\n```\n", "text\x85```python\n%s\n```\n", "```python\n%s\n",
                "Text\n\n    ```python\n    %s\n    ```\n", "- a\n\n\t```python\n\t%s\n\t```\n", "```inline``` text\n```python\n%s\n```\n",
                "```python\nx = 1\n ```\n%s\n```\n", "   ```python\n   x = 1\n```\n```python\n%s\n```\n", "```python\nx = 1\n```\n%s\n",
                "```python\nx = 1\n```\n\n```\n%s\n```\n", "``` python`\n%s\n```\n"):
        only(in_brief(CLEAN["BRIEF.md"] + "\n" + doc % line), "SECRET")
    # and a block before the place where the reading stops is still followed
    ok = CLEAN["BRIEF.md"] + '\n```python\napi_key = os.environ["OPENAI_API_KEY"]\n```\n\n<!-- a note -->\n\n> ```yaml\n> a: 1\n> ```\n'
    assert codes(in_brief(ok)) == []


@case
def words_and_labels_are_not_credentials():
    for body in ('{"Password": "Passwort", "Enter your password": "Passwort eingeben"}\n', '{"token": "Covid-19", "tag": "B-DIS"}\n',
                 "POSTGRES_PASSWORD=%s\nJWT_SECRET=%s\nEXA_API_KEY=%s\n" % ("postgres", "change-me-to-32-characters", "replace-me")):
        assert codes(with_file("configs/extra.txt", body)) == [], body


@case
def notebook_with_plots_is_searched_too():
    # 2.5 MB of output: files over 2 MB used to be skipped without a word
    nb = json.dumps({"cells": [{"source": ['API_KEY = "%s"\n' % FAKE], "outputs": [{"image/png": "iVBO" * 625_000}]}]})
    assert codes(with_file("nb/a.ipynb", nb)) == [("error", "SECRET"), ("warn", "LARGE_FILE"), ("warn", "NOTEBOOK_OUTPUT")]


@case
def file_too_big_to_search_is_reported():
    limit, C.READ_LIMIT = C.READ_LIMIT, 5_000
    try:
        only(with_file("data/all.txt", "x" * 6_000), "NOT_READ", level="warn")
    finally:
        C.READ_LIMIT = limit


@case
def github_token_in_a_doc():
    tok = "ghp_" + "a1B2c3D4e5F6" * 3
    s = CLEAN["START_HERE.md"].replace("1. Setup:", "1. Use my token %s. Setup:" % tok)
    only(bundle({"START_HERE.md": s}), "SECRET")


@case
def placeholders_are_not_secrets():
    s = CLEAN["START_HERE.md"].replace("1. Setup:", "1. Put `api_key = <your key>` and `token=xxxxxxxx` in .env. Setup:")
    assert ("error", "SECRET") not in codes(bundle({"START_HERE.md": s}))


@case
def real_env_file_is_refused_example_is_fine():
    assert ("error", "CRED_FILE") in codes(bundle({".env": "A=1\n"}))
    assert ("error", "CRED_FILE") not in codes(bundle({".env.example": "A=<value>\n"}))


@case
def absolute_paths_with_a_username():
    for p in ("/Users/jdoe/proj/data.csv", "/home/jdoe/data.csv", "C:\\Users\\jdoe\\data.csv", "C:/Users/jdoe/data.csv"):
        y = DEV_YAML.replace("<DATA_DIR>", p)
        m = CLEAN["MANIFEST.md"].replace(sha(DEV_YAML), sha(y))
        only(bundle({"files/configs/dev.yaml": y, "MANIFEST.md": m}), "ABS_PATH")


@case
def generic_example_paths_are_allowed():
    s = CLEAN["START_HERE.md"].replace("1. Setup:", "1. Not `/Users/you/...` or `C:/Users/<name>/`. Setup:")
    assert codes(bundle({"START_HERE.md": s})) == []


@case
def sender_login_found_anywhere():
    b = CLEAN["BRIEF.md"].replace("## Open questions", "Ask jdoe on Slack.\n\n## Open questions")
    only(bundle({"BRIEF.md": b}), "USERNAME", users=["jdoe"])
    assert codes(bundle({"BRIEF.md": b})) == []  # only checked when the name is given


@case
def git_folder_and_caches_are_flagged():
    d = bundle()
    os.makedirs(os.path.join(d, "files", ".git"))
    os.makedirs(os.path.join(d, "files", "src", "__pycache__"))
    assert codes(d) == [("error", "JUNK")]
    assert sum(f["code"] == "JUNK" for f in C.check(d)) == 2


@case
def large_included_file_warns():
    big = "x" * 1_100_000
    m = CLEAN["MANIFEST.md"] + "| data/all.txt | include | 1.1 MB | %s | files/data/all.txt |\n" % sha(big)
    only(bundle({"files/data/all.txt": big, "MANIFEST.md": m}), "LARGE_FILE", level="warn")


@case
def notebook_outputs_warn():
    nb = json.dumps({"cells": [{"cell_type": "code", "source": "1+1", "outputs": [{"text": "2"}]}]})
    m = CLEAN["MANIFEST.md"] + "| nb/a.ipynb | include | 1 KB | %s | files/nb/a.ipynb |\n" % sha(nb)
    only(bundle({"files/nb/a.ipynb": nb, "MANIFEST.md": m}), "NOTEBOOK_OUTPUT", level="warn")


@case
def cli_exit_codes_and_json():
    run = lambda *a: subprocess.run([sys.executable, SCRIPT, *a], capture_output=True, text=True)
    ok = run(bundle(), "--json")
    assert ok.returncode == 0 and json.loads(ok.stdout)["errors"] == 0, ok.stdout
    bad = run(bundle(drop=["MANIFEST.md"]))
    assert bad.returncode == 1 and "MISSING_DOC" in bad.stdout, bad.stdout
    assert run(os.path.join(HERE, "no-such-dir")).returncode == 2


if __name__ == "__main__":
    passed = 0
    try:
        for f in CASES:
            try:
                f()
                passed += 1
                print("ok  ", f.__name__)
            except AssertionError as e:
                print("FAIL", f.__name__, e)
    finally:
        for d in _made:
            shutil.rmtree(d, ignore_errors=True)
    print("%d/%d passed" % (passed, len(CASES)))
    sys.exit(0 if passed == len(CASES) else 1)
