#!/usr/bin/env python3
"""Deterministic tests for first-reader's bundled scripts (eval tier 2b).

Self-contained: builds fixtures in a tempdir, exercises skim/feed/signals/
recall, exits 0 on pass, 1 on first failure. No network, stdlib only.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SKILL = Path(__file__).resolve().parents[2] / "first-reader" / "scripts"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
FAILED = []


def check(name, cond, detail=""):
    status = "ok" if cond else "FAIL"
    print(f"[{status}] {name}" + (f"  {detail}" if detail and not cond else ""))
    if not cond:
        FAILED.append(name)


def run(script, *args, expect_fail=False):
    r = subprocess.run([sys.executable, str(SKILL / script), *map(str, args)],
                       capture_output=True, text=True)
    if expect_fail:
        return r
    if r.returncode != 0:
        check(f"{script} {args[0] if args else ''} exits 0", False, r.stderr[:200])
        sys.exit(1)
    return r


def main():
    hollow = FIXTURES / "hollow-clean.md"
    human = FIXTURES / "human-tells.md"

    # --- skim.py: the scanner view must not leak the full text -------------
    out = run("skim.py", human).stdout
    full = human.read_text()
    body_words = len(full.split())
    leaked = sum(1 for w in out.split() if len(w) > 3 and w in full)
    check("skim withholds most of the text", leaked < body_words * 0.55,
          f"leaked~{leaked}/{body_words}")
    check("skim shows heading", "# The outage was a for loop" in out)
    check("skim surfaces fixation numbers", "4,100" in out)
    check("skim states read time and screens", "phone screens" in out)

    with tempfile.TemporaryDirectory() as td:
        draft = Path(td) / "cjk.md"
        for lang, first, second in [
            ("ja", "これは最初の文です。", "次の文は見せません。"),
            ("zh", "这是第一句话！", "后面的内容不该出现。"),
            ("cjk", "これが問題です？", "これは後続の文です。"),
        ]:
            draft.write_text(first + second, encoding="utf-8")
            skimmed = run("skim.py", draft, "--lang", lang).stdout
            check(f"skim stops at the first {lang} sentence without spaces",
                  first in skimmed and second not in skimmed)

        draft = Path(td) / "headings.md"
        blocks = ["# Garden notes", "The first tulip\nopened. The rest are closed.",
                  "## Next steps", "- Water the seedlings\n- Label the pots",
                  "## Weather", "Rain is likely. Bring a coat.",
                  "### Tomorrow", "We will check the beds before the sun comes up."]
        excerpt = ("# Garden notes\nThe first tulip opened.\n## Next steps\n"
                   "  Water the seedlings\n  Label the pots\n## Weather\nRain is likely.\n"
                   "### Tomorrow\nWe will check the beds before the sun comes ...\n")
        for gap in ("\n", "\n\n"):
            draft.write_text(gap.join(blocks), encoding="utf-8")
            skimmed = run("skim.py", draft).stdout
            check(f"skim keeps headings and excerpts with separator {gap!r}", excerpt in skimmed, skimmed)

        code = "```python\n# A comment\nprint('hello')\n```"
        draft.write_text(f"# Example\n{code}\n## End", encoding="utf-8")
        skimmed = run("skim.py", draft).stdout
        check("skim ignores headings inside code fences",
              "## End" in skimmed and "# A comment" not in skimmed, skimmed)
        draft.write_text(code, encoding="utf-8")
        skimmed = run("skim.py", draft).stdout
        check("a comment alone does not turn a code sample into a heading",
              "```python # A comment print('hello') ```" in skimmed, skimmed)

        draft.write_text(f"{code}\n## Notes\nWe have news.", encoding="utf-8")
        skimmed = run("skim.py", draft).stdout
        check("skim keeps the code sample before a heading",
              "```python # A comment print('hello') ```\n## Notes\nWe have news." in skimmed, skimmed)

        draft.write_text("A wrapped sentence\n#hashtag\n####### still continues. More text.", encoding="utf-8")
        skimmed = run("skim.py", draft).stdout
        check("skim leaves non-heading hashes in the paragraph",
              "A wrapped sentence #hashtag ####### still continues.\n" in skimmed, skimmed)

        draft = Path(td) / "list.md"
        for item, shown in [
            ("- 40% fewer pages at night", "40% fewer pages at night"),
            ("* 3x faster cold starts", "3x faster cold starts"),
            ("- **Zero** data loss", "**Zero** data loss"),
            ("- -5% churn", "-5% churn"),
            ("1. 12 engineers trained", "12 engineers trained"),
            ("1.5x more traffic", "1.5x more traffic"),
            ("> 2024 was the worst year", "2024 was the worst year"),
            ("> - 7 outages", "7 outages"),
        ]:
            draft.write_text(item + "\n", encoding="utf-8")
            skimmed = run("skim.py", draft).stdout
            check(f"skim keeps the text of {item!r}", f"\n  {shown}\n" in skimmed, skimmed)

    # --- signals.py: fixtures must separate on the costly/portable axes ---
    sig = lambda f: json.loads(run("signals.py", f, "--json").stdout)
    h, d = sig(human), sig(hollow)
    check("hollow fixture is ~fully portable", d["portable_sentences"]["share"] >= 0.9,
          str(d["portable_sentences"]["share"]))
    check("hollow fixture pays no costly signals",
          d["costly"]["numbers"]["count"] == 0 and d["costly"]["first_person_sentences"] == 0)
    check("human fixture is mostly non-portable", h["portable_sentences"]["share"] <= 0.35,
          str(h["portable_sentences"]["share"]))
    check("human fixture pays costly signals",
          h["costly"]["numbers"]["count"] >= 5
          and h["costly"]["admissions_against_interest"]["count"] >= 1)
    check("unit-bearing specifics counted (v2.3, 48MB class)",
          sig(FIXTURES / "tiny.md")["costly"]["numbers"]["count"] >= 3)

    with tempfile.TemporaryDirectory() as td:
        draft = Path(td) / "numbers.txt"
        draft.write_text("We used 4 workers, paid $3M and tested v2.3 with 48MB in 2:47am runs.", encoding="utf-8")
        measured = sig(draft)["costly"]["numbers"]
        check("single-digit and currency specifics retain complete tokens",
              measured["count"] == 5 and measured["sample"] == ["4", "$3M", "v2.3", "48MB", "2:47am"],
              str(measured))

    # --- feed.py: the arrow of time is actually enforced -------------------
    with tempfile.TemporaryDirectory() as td:
        s = Path(td) / "sess"
        start = run("feed.py", "start", human, "--session", s, "--persona", "t").stdout
        check("feed shows chunk 1 only", "CHUNK 1/" in start and "for loop" in start)
        check("feed shows remaining budget", "words remain" in start)
        n_chunks = int(start.split("CHUNK 1/")[1].split()[0])
        check("feed withholds later chunks",
              "Cheap question" not in start)  # the fixture's last line
        r = run("feed.py", "next", s, "--log", "hi", expect_fail=True)
        check("feed refuses trivial log entries", r.returncode != 0 and "REFUSED" in (r.stdout + r.stderr))
        r2 = run("feed.py", "next", s, "--log",
                 "needle=+1 expected postmortem, got confession; leaning in").stdout
        check("feed releases chunk 2 after a real log", "CHUNK 2/" in r2)
        run("feed.py", "quit", s, "--log", "needle=-2 persona is out of patience here, stopping")
        t = run("feed.py", "transcript", s).stdout
        check("transcript records quit point", "QUIT" in t and f"of {n_chunks} chunks" in t)
        q = run("recall.py", s).stdout
        check("recall bundle contains quiz and log", "SAYBACK" in q and "needle=+1" in q)
        check("recall bundle withholds unread draft text", "Cheap question" not in q)

        run("feed.py", "quit", s, "--log", "needle=-2 final: still stopped at the same passage")
        state = json.loads((s / "state.json").read_text())
        check("a later file-mode reaction preserves the original quit point",
              state["quit_at"] == 2 and "quit at chunk 2" in run("recall.py", s).stdout)

    with tempfile.TemporaryDirectory() as td:
        draft = Path(td) / "short.md"
        draft.write_text("A short piece that fits in one passage.")
        session = Path(td) / "session"
        run("feed.py", "start", draft, "--session", session)
        run("feed.py", "next", session, "--log", "needle=1 the short piece reached its ending here")
        run("feed.py", "quit", session, "--log", "needle=1 final: the ending was clear and complete")
        entries = [json.loads(line) for line in (session / "log.jsonl").read_text().splitlines()]
        check("file-mode final reaction after END belongs to the last passage",
              entries[-1]["chunk"] == 1 and not entries[-1]["quit"])

    # --- feed.py served mode: no-lookahead as mechanism ---------------------
    with tempfile.TemporaryDirectory() as td:
        draft = Path(td) / "d.md"
        draft.write_text(("zebra " * 90).strip() + ".\n\n" + ("quokka " * 90).strip() + ".\n")
        run_dir = Path(td) / "run"
        ready = Path(td) / "ready.json"
        srv = subprocess.Popen([sys.executable, str(SKILL / "feed.py"), "serve", str(draft),
                                "--run", str(run_dir), "--readers", "a,b", "--dwell", "0.02",
                                "--ready-file", str(ready)],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            for _ in range(50):
                if ready.exists():
                    break
                time.sleep(0.1)
            addr = json.loads(ready.read_text())
            env_a = dict(os.environ, READER_FEED=addr["readers"]["a"])
            def rd(*a, env=env_a):
                return subprocess.run([sys.executable, str(SKILL / "feed.py"), *a],
                                      capture_output=True, text=True, env=env)
            on_disk = lambda: any("quokka" in f.read_text() or "zebra" in f.read_text()
                                  for f in run_dir.rglob("*") if f.is_file())
            check("served: nothing of the piece on disk before reading", not on_disk())
            s1 = rd("start").stdout
            check("served: start shows passage 1 only", "zebra" in s1 and "quokka" not in s1)
            s1b = rd("start").stdout
            check("served: a second start re-shows, never advances", "nothing advanced" in s1b and "quokka" not in s1b)
            r = rd("next", "--log", "needle=0 expected words, got words, nothing felt")
            check("served: advancing faster than a person could read is refused",
                  r.returncode != 0 and "too fast" in (r.stdout + r.stderr))
            time.sleep(2.2)
            r2 = rd("next", "--log", "needle=0 expected words, got words, nothing felt")
            check("served: after the dwell floor the next passage is released", "quokka" in r2.stdout)
            check("served: still nothing on disk while another reader is unfinished", not on_disk())
            bad = rd("start", env=dict(os.environ, READER_FEED=addr["base"] + "/notatoken"))
            check("served: an unknown token gets nothing", bad.returncode != 0 and "zebra" not in bad.stdout)
            rd("quit", "--log", "needle=0 final: the end, nothing more to say here")
            env_b = dict(os.environ, READER_FEED=addr["readers"]["b"])
            rd("start", env=env_b)
            rd("quit", "--log", "needle=-2 I am stopping before the second passage", env=env_b)
            rd("quit", "--log", "needle=-2 final: my reading stopped in passage one", env=env_b)
            progress = json.loads(rd("progress", "--admin", addr["admin"]).stdout)
            check("served: later reactions preserve an early stop",
                  progress["b"]["quit_at"] == 1)
            rd("close", "--admin", addr["admin"])
            time.sleep(0.5)
            check("served: close writes state.json in the layout room.py expects",
                  (run_dir / "a" / "state.json").exists() and (run_dir / "b" / "state.json").exists()
                  and len(json.loads((run_dir / "a" / "state.json").read_text())["chunks"]) == 2)
            t = rd("transcript", str(run_dir / "a")).stdout
            check("served: transcript reads back from the closed run", "FINAL" in t and "the end" in t)
            b_state = json.loads((run_dir / "b" / "state.json").read_text())
            b_entries = [json.loads(line) for line in (run_dir / "b" / "log.jsonl").read_text().splitlines()]
            check("served: saved stop and reaction retain the observed passage",
                  b_state["quit_at"] == 1 and b_entries[-1]["chunk"] == 1
                  and b_entries[-1]["quit"])
        finally:
            srv.kill()

    # --- feed.py chunking sanity -------------------------------------------
    with tempfile.TemporaryDirectory() as td:
        big = Path(td) / "big.md"
        big.write_text("word " * 500)  # one 500-word paragraph
        s2 = Path(td) / "s2"
        out = run("feed.py", "start", big, "--session", s2, "--persona", "t").stdout
        n = int(out.split("CHUNK 1/")[1].split()[0])
        check("oversized paragraphs are split into beats", n >= 3, f"chunks={n}")

        def passages(text):
            draft, session = Path(td) / "draft.md", Path(td) / "session"
            draft.write_text(text, encoding="utf-8")
            run("feed.py", "start", draft, "--session", session)
            return json.loads((session / "state.json").read_text())["chunks"]

        prose = "We moved the job to a queue, and for a week it looked like it had worked. "
        lines = [f"{i}. **Step {i}** Restart worker {i}, then wait until the dashboard is green again." for i in range(1, 25)]
        got = passages("\n".join(lines))
        check("a long list is cut between its items and keeps its lines",
              len(got) >= 3 and "\n".join(got).split("\n") == lines, str(got)[:200])
        rows = ["| run | loss |", "|---|---|"] + [f"| run {i} | 0.{i} |" for i in range(60)]
        check("a long table is cut between its rows", "\n".join(passages("\n".join(rows))).split("\n") == rows)

        code = [f"total_{i} = add(total_{i - 1}, {i})  # step {i} of the sum" if i % 5 else "" for i in range(1, 40)]
        got = passages("```python\n" + "\n".join(code) + "\n```")
        check("every part of a long code block is a code block",
              len(got) >= 3 and all(c.startswith("```python\n") and c.endswith("\n```") for c in got), str(got)[:200])
        check("a long code block keeps its lines",
              [ln for c in got for ln in c.split("\n")[1:-1]] == code, str(got)[:200])
        got = passages(prose * 5 + "\n\n```sh\nnpm ci\n\nnpm test\n```\n\nDone.")
        check("a blank line does not cut a code block", any("```sh\nnpm ci\n\nnpm test\n```" in c for c in got), str(got)[-200:])

        got = passages("\n\n".join(f"## Part {i}\n{prose * 6}" for i in range(8)))
        check("a heading right above its text does not release the whole draft at once", len(got) == 8, f"chunks={len(got)}")
        for before in ("", prose * 2 + "\n\n"):
            got = passages(f"{before}## The outage\n\n{prose * 20}")
            check("a heading stays with the long paragraph below it",
                  sum(c.startswith("## The outage\n\nWe moved") for c in got) == 1 and not any(c.endswith("outage") for c in got),
                  str([c[:40] for c in got]))

        zh = "我们把任务移到了队列里，一周之内看起来一切正常。后来夜里两点，报警响了，所有人都醒了！"
        for name, text in (("paragraphs", "\n\n".join([zh * 3] * 12)), ("one paragraph", zh * 36)):
            got = passages(text)
            check(f"a Chinese draft is released in passages, too ({name})",
                  len(got) >= 6 and "".join("".join(got).split()) == zh * 36 and all(c[-1] in "。！" for c in got),
                  str([len(c) for c in got]))

        # Markdown fence pairing, indentation, tilde fences, and NUL safety
        inline_ticks = f"```inline``` starts this line.\n\n{prose * 6}\n\n{prose * 6}"
        got = passages(inline_ticks)
        check("backticks in a backtick info string do not open a fence",
              len(got) >= 2 and got[0].startswith("```inline``` starts this line."), str([c[:40] for c in got]))

        nested_fence = "````markdown\nExample:\n```python\nx = 1\n\ny = 2\n```\n````\n\nDone."
        got = passages(nested_fence)
        check("a shorter inner fence does not close a longer outer fence",
              any("```python\nx = 1\n\ny = 2\n```\n````" in c for c in got), str(got))

        longer_closer_code = [f"step_{i} = run_task({i}, retries=3)  # verify step {i} output" for i in range(1, 35)]
        got = passages("```python\n" + "\n".join(longer_closer_code) + "\n````")
        check("a closer at least as long as the opener closes and splits cleanly",
              len(got) >= 2 and all(c.startswith("```python\n") and c.endswith("\n````") for c in got),
              str([c[:30] for c in got]))

        indented_tilde = [f"  line_{i} = compute_value({i}, mode='fast')  # note ``` not a closer" for i in range(1, 35)]
        got = passages("  ~~~python\n" + "\n".join(indented_tilde) + "\n  ~~~~")
        check("indented tilde fences preserve indentation and marker across split chunks",
              len(got) >= 2
              and all(c.startswith("  ~~~python\n") and c.endswith("\n  ~~~~") for c in got)
              and [ln for c in got for ln in c.split("\n")[1:-1]] == indented_tilde,
              str([c[:40] for c in got]))

        nul_draft = f"Header with\0nul byte.\n\n{prose * 6}\n\n{prose * 6}"
        got = passages(nul_draft)
        check("literal NUL bytes are preserved, not turned into newlines",
              any("with\0nul" in c for c in got), str(got[:1]))

        # Oversized single code line and heading runs within passage limits
        long_code_line = "SELECT " + ", ".join(f"col_{i} AS alias_{i}" for i in range(120)) + " FROM events;"
        got = passages(f"```sql\n{long_code_line}\n```")
        check("an oversized single code line is split into fenced passages within limits",
              len(got) >= 3
              and all(c.startswith("```sql\n") and c.endswith("\n```") for c in got)
              and all(len(c.split()) <= 200 for c in got),
              str([(len(c.split()), c[:25], c[-10:]) for c in got]))

        heading_run = "\n\n".join(
            f"## Section {i}: how the queue outage unfolded across cluster node {i}"
            for i in range(1, 35)
        )
        got = passages(heading_run)
        check("a long heading run stays within passage limits",
              len(got) >= 3 and all(len(c.split()) <= 200 for c in got),
              str([len(c.split()) for c in got]))

        oversized_heading = "# " + " ".join(f"headingword{i}" for i in range(260))
        got = passages(oversized_heading)
        check("an oversized single heading is split within passage limits",
              len(got) >= 2 and all(len(c.split()) <= 200 for c in got),
              str([len(c.split()) for c in got]))

        # Nested list indentation and table rows with punctuation
        nested_list = []
        for i in range(1, 16):
            nested_list.append(f"- Top item {i}: check queue depth before restarting workers.")
            nested_list.append(f"  - Child {i}a: confirm alert {i} cleared cleanly.")
            nested_list.append(f"    1. Substep {i}a-1: inspect log shard {i} for timeouts.")
        got = passages("\n".join(nested_list))
        check("a long nested list preserves indentation across chunk cuts",
              len(got) >= 3 and "\n".join(got).split("\n") == nested_list,
              str([c[:60] for c in got]))

        punct_rows = ["| run | notes |", "|---|---|"] + [
            f"| run {i} | Loss dropped. Retried? Yes! |" for i in range(45)
        ]
        got = passages("\n".join(punct_rows))
        check("a long table with sentence punctuation in cells cuts only between rows",
              len(got) >= 3 and "\n".join(got).split("\n") == punct_rows,
              str([c[:60] for c in got]))

        # Single-char CJK paragraphs accumulate without rounding to zero
        got = passages("猫\n\n" * 500)
        check("single-character CJK paragraphs still respect passage limits",
              len(got) >= 3
              and "".join("".join(got).split()) == "猫" * 500
              and all(c.count("猫") <= 400 for c in got),
              str([c.count("猫") for c in got]))

        # Four-space-indented literal backticks inside a fence do not close it early
        indented_ticks_code = ["    ```"] + [f"line_{i} = run_example({i})" for i in range(1, 140)]
        got = passages("```markdown\n" + "\n".join(indented_ticks_code) + "\n```")
        check("4-space-indented backticks inside a fence do not prematurely close it",
              len(got) >= 2
              and all(c.startswith("```markdown\n") and c.endswith("\n```") for c in got)
              and [ln for c in got for ln in c.split("\n")[1:-1]] == indented_ticks_code,
              str([(c[:30], c[-15:]) for c in got]))

    # --- room.py: the Reading Room builds from raw sessions ----------------
    with tempfile.TemporaryDirectory() as td:
        run_dir = Path(td)
        for name, logs in {
            "keen": ["needle=+2 expected setup, got a confession; leaning in",
                     "needle=+1 expected mechanism, got it; still reading",
                     "needle=+1 final: finished, satisfied with the close"],
            "bored": ["needle=0 expected news, got things I already knew; started skimming",
                      "needle=-2 quitting: nothing here I could not recite myself"],
        }.items():
            s = run_dir / name
            run("feed.py", "start", human, "--session", s, "--persona", name)
            run("feed.py", "next", s, "--log", logs[0])
            if len(logs) == 3:
                run("feed.py", "next", s, "--log", logs[1])
                run("feed.py", "next", s, "--log", "needle=+1 expected more, got the fix section")
                run("feed.py", "quit", s, "--log", logs[2])
            else:
                run("feed.py", "quit", s, "--log", logs[1])
        run("room.py", run_dir, "--out", run_dir / "room.html")
        page = (run_dir / "room.html").read_text()
        check("room renders every passage", page.count('class="chunk"') >= 3)
        check("room renders the quit fold line", "stopped here" in page and "never saw anything below" in page)
        check("room marks passages the quitter never saw", "data-unseen-" in page)
        check("room parses needles from raw logs", 'class="chip nm2"' in page and 'class="chip n2"' in page)
        check("room is a report: nothing to send, no notes channel", "fb-state" not in page and "sendNotes" not in page
              and "serve.py" not in page and 'onclick="decide' not in page)
        check("room hides lenses that lack data", 'id="lensMem"' not in page)
        check("room auto-excerpts strip the needle prefix",
              "expected setup, got a confession" in page and "needle=+2 expected setup" not in page)
        ann = run_dir / "room-annotations.json"
        ann.write_text(json.dumps({"memory_phrases": ["retry loop"],
                                   "flags": {"1": "best moment"},
                                   "verdict_lead": "One reader quit; one finished."}))
        run("room.py", run_dir, "--out", run_dir / "room2.html")
        page2 = (run_dir / "room2.html").read_text()
        check("annotations add the memory lens and flags",
              'id="lensMem"' in page2 and 'mark class="mem"' in page2 and "best moment" in page2)
        check("annotations set the verdict", "One reader quit; one finished." in page2)

        # --- ask.py: readers can be consulted from their own logs -----------
        (run_dir / "skim.txt").write_text("A listicle. Moving on. Decided by the title.")
        q = run("ask.py", run_dir, "keen", "what kept you reading past the first passage?").stdout
        check("ask: the bundle carries the reader's persona, log, and the question",
              "keen" in q and "expected setup, got a confession" in q and "what kept you reading" in q)
        check("ask: the bundle never carries the draft", "Cheap question" not in q and "for loop" not in q)
        check("ask: readers may not propose rewrites", "Never suggest rewrites" in q)
        qs = run("ask.py", run_dir, "skim", "what would have made you open it?").stdout
        check("ask: the skimmer answers from their decision alone", "Moving on" in qs and "never the full text" in qs)
        qa = run("ask.py", run_dir, "all", "did anything stick?").stdout
        check("ask: 'all' bundles every reader and the skimmer",
              qa.count("===== reader:") == 3 and "reader: skim" in qa)
        r = run("ask.py", run_dir, "nobody", "hi", expect_fail=True)
        check("ask: an unknown reader is an error, not an invention", r.returncode != 0 and "no reader" in r.stderr)

        # --- the page shows the skimmer's verdict, and no fixes ---------------
        ann.write_text(json.dumps({"verdict_lead": "v", "skim": {"commits": False, "said": "A listicle. Moving on."}}))
        run("room.py", run_dir, "--out", run_dir / "room-s.html")
        ps = (run_dir / "room-s.html").read_text()
        check("page: the skimmer's verdict is on the page", "the skimmer moved on" in ps and "A listicle. Moving on." in ps)
        check("page: the author is told the readers can be consulted", '"ask' in ps and "ask the skimmer" in ps)
        check("page: no suggested fixes anywhere", "SUGGESTED FIX" not in ps and "fix it" not in ps and "fcard" not in ps)

        # --- previous-run strip: revision reads as progress -----------------
        ann.write_text(json.dumps({"verdict_lead": "Again.",
                                   "previous": {"summary": "Last time one reader quit.",
                                                "run": str(run_dir)}}))
        run("room.py", run_dir, "--out", run_dir / "room-again.html")
        again = (run_dir / "room-again.html").read_text()
        check("re-run page draws last time's strip above this time's",
              'class="scrub prev"' in again and "last time (" in again
              and again.index('class="scrub prev"') < again.index('class="scrub" role="group"'))
        check("re-run page states what changed", "Since last time:" in again and "Last time one reader quit." in again)


    print()
    if FAILED:
        print(f"{len(FAILED)} failure(s): {FAILED}")
        sys.exit(1)
    print("all first-reader script tests passed")


if __name__ == "__main__":
    main()
