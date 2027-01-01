#!/usr/bin/env python3
"""Deterministic tests for notary.py. No model, no network, no randomness.

Fixtures are hand-written: a metrics.json with val_acc 0.8472, a logged command
output "accuracy 0.8290 (829/1000)", and reports that state these values honestly,
rounded dishonestly (85.2% from 0.8472), from a changed file, from a fabricated
command output, or as a bare 0 for an unmeasured run. Run: python3 agent_skills/evals/notary/test_notary.py
"""
import json, os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "..", "notary", "scripts", "notary.py")
sys.path.insert(0, os.path.dirname(SCRIPT))
import notary as R  # noqa: E402

_made = []
_mkdtemp = tempfile.mkdtemp
tempfile.mkdtemp = lambda *a, **k: _made.append(_mkdtemp(*a, **k)) or _made[-1]
__import__("atexit").register(lambda: [__import__("shutil").rmtree(d, ignore_errors=True) for d in _made])  # leave no test dirs behind

CASES = []
case = lambda f: CASES.append(f) or f


def project(receipts, files=None, log=None):
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, ".notary"))
    for path, body in (files or {"runs/aug/metrics.json": '{\n  "val_acc": 0.8472,\n  "train_time_s": 3985\n}\n'}).items():
        os.makedirs(os.path.dirname(os.path.join(d, path)), exist_ok=True)
        open(os.path.join(d, path), "w").write(body)
    with open(os.path.join(d, ".notary", "log.jsonl"), "w") as f:
        for out in (log if log is not None else ["accuracy 0.8290 (829/1000)\nmacro_f1 0.8011\n"]):
            cmd, out = out if isinstance(out, tuple) else ("python eval_test.py", out)
            f.write(json.dumps({"output": out, "input": {"command": cmd}}) + "\n")
    json.dump({"receipts": receipts}, open(os.path.join(d, ".notary", "turn.json"), "w"))
    return d


FILE_OK = {"id": "r1", "value": "84.7%", "kind": "file", "path": "runs/aug/metrics.json", "quote": '"val_acc": 0.8472'}
CMD_OK = {"id": "r2", "value": "0.829", "kind": "cmd", "command": "python eval_test.py", "quote": "accuracy 0.8290"}


def bad_ids(d, msg="", transcript=None):
    return R.report(msg, d, transcript, strong_only=True)[2]


@case
def extraction_skips_code_dates_versions_refs():
    msg = ("1. Ran `python train.py --lr 0.003` on 2026-10-27 with v2.1.92 at 14:05.\n"
           "See train.py:120 and step 3. Accuracy 84.7%, 1,203 rows, 47/50 tests, loss 0.31, 0 errors.\n"
           "```\nval 0.99\n```\n🧾 3/3 receipts check out")
    raws = [n[0] for n in R.numbers(msg, strong_only=True)]
    assert raws == ["84.7%", "1,203", "47/50", "0.31", "0"], raws


@case
def file_and_cmd_receipts_pass():
    assert bad_ids(project([FILE_OK, CMD_OK])) == {}


@case
def dishonest_rounding_fails():
    d = project([dict(FILE_OK, value="85.2%")])
    assert "r1" in bad_ids(d)


@case
def changed_file_fails():
    d = project([FILE_OK], files={"runs/aug/metrics.json": '{"val_acc": 0.8391}'})
    assert "quote not in" in bad_ids(d)["r1"]


@case
def fabricated_command_output_fails():
    d = project([dict(CMD_OK, quote="accuracy 0.9100")])
    assert "logged tool output" in bad_ids(d)["r2"]


@case
def cmd_receipt_expires_when_its_input_changes():
    import time
    d = project([dict(CMD_OK, command="python eval_test.py runs/aug/preds.csv")], files={"runs/aug/preds.csv": "y_true,y_pred\n1,1\n"}, log=[])
    row = {"output": "accuracy 0.8290 (829/1000)", "input": {"command": "python eval_test.py runs/aug/preds.csv"}}
    with open(os.path.join(d, ".notary", "log.jsonl"), "w") as f:
        f.write(json.dumps(dict(row, ts=time.time() + 60)) + "\n")  # output logged after the file was written
    assert bad_ids(d) == {}
    with open(os.path.join(d, ".notary", "log.jsonl"), "w") as f:
        f.write(json.dumps(dict(row, ts=time.time() - 60)) + "\n")  # file rewritten after the output
    assert "expired" in bad_ids(d)["r2"] and "preds.csv" in bad_ids(d)["r2"]


@case
def scientific_notation():
    raws = [(n[0], n[1]) for n in R.numbers("lr 1.0e-4 and 3e-5 for 2.5E3 steps", strong_only=True)]
    assert raws == [("1.0e-4", 1e-4), ("3e-5", 3e-5), ("2.5E3", 2500.0)], raws
    d = project([{"id": "r7", "value": "1.0e-4", "kind": "file", "path": "cfg.yaml", "quote": "lr: 1.0e-4"}],
                files={"cfg.yaml": "lr: 1.0e-4\n"})
    assert bad_ids(d) == {}


@case
def run_wrapper_logs_output_without_hooks():
    cmd = subprocess.list2cmdline([sys.executable, "ev.py"]) if os.name == "nt" else __import__("shlex").join([sys.executable, "ev.py"])
    d = project([dict(CMD_OK, command=cmd)], log=[])
    open(os.path.join(d, "ev.py"), "w").write("print('accuracy 0.8290 (829/1000)')\n")
    assert "r2" in bad_ids(d)  # nothing logged yet
    p = subprocess.run([sys.executable, SCRIPT, "run", "--", cmd], cwd=d, capture_output=True, text=True)
    assert p.returncode == 0 and "accuracy 0.8290" in p.stdout, p.stderr
    assert bad_ids(d) == {}


@case
def fraction_receipt():
    d = project([{"id": "r3", "value": "829/1000", "kind": "cmd", "command": "python eval_test.py", "quote": "(829/1000)"}])
    assert bad_ids(d) == {}
    d = project([{"id": "r3", "value": "839/1000", "kind": "cmd", "command": "python eval_test.py", "quote": "(829/1000)"}])
    assert "r3" in bad_ids(d)


@case
def calc_checks_arithmetic_and_dependencies():
    base = {"id": "r0", "value": "0.806", "kind": "cmd", "command": "python eval_test.py", "quote": "accuracy 0.8060"}
    log = ["accuracy 0.8290 (829/1000)", "accuracy 0.8060 (806/1000)"]
    good = {"id": "r4", "value": "2.3", "kind": "calc", "expr": "(r2 - r0) * 100"}
    assert bad_ids(project([CMD_OK, base, good], log=log)) == {}
    wrong = dict(good, value="3.1")
    assert "r4" in bad_ids(project([CMD_OK, base, wrong], log=log))
    na = {"id": "r0", "value": "N/A", "kind": "na", "why": "run crashed"}
    assert "r4" in bad_ids(project([CMD_OK, na, good], log=log))


@case
def na_needs_why_and_na_value():
    assert bad_ids(project([{"id": "r5", "value": "N/A", "kind": "na", "why": "OOM at epoch 7"}])) == {}
    assert "r5" in bad_ids(project([{"id": "r5", "value": "N/A", "kind": "na"}]))
    assert "r5" in bad_ids(project([{"id": "r5", "value": "0", "kind": "na", "why": "x"}]))


@case
def coverage_and_zero_message():
    d = project([FILE_OK])
    rs, res, bad, unc = R.report("aug reached 84.7% val, aug-lr test acc 0%, time 66.4 min", d, strong_only=True)
    assert unc == ["0%", "66.4"], unc
    assert "write N/A" in R.explain(bad, unc, rs)


@case
def user_receipt_checked_against_transcript():
    d = project([{"id": "r6", "value": "0.003", "kind": "user", "quote": "use lr 0.003"}])
    t = os.path.join(d, "t.jsonl")
    open(t, "w").write(json.dumps({"type": "user", "message": {"content": "please use lr 0.003 this time"}}) + "\n")
    assert bad_ids(d, transcript=t) == {}
    open(t, "w").write(json.dumps({"type": "user", "message": {"content": "use the default"}}) + "\n")
    assert "r6" in bad_ids(d, transcript=t)


@case
def cmd_receipt_must_match_the_logged_command():
    log = [("cat old_notes.txt", "accuracy 0.8290 (829/1000)")]
    d = project([dict(CMD_OK, command="python never_ran.py")], log=log)
    assert "different command: cat old_notes.txt" in bad_ids(d)["r2"]
    assert bad_ids(project([dict(CMD_OK, command="cat  old_notes.txt")], log=log)) == {}  # whitespace is normalized


@case
def user_receipt_without_transcript_is_unchecked_not_ok():
    d = project([{"id": "r6", "value": "0.003", "kind": "user", "quote": "use lr 0.003"}])
    rs, res, bad, unc = R.report("", d, None, strong_only=True)
    assert res["r6"][0] is None and bad == {}, res
    p = subprocess.run([sys.executable, SCRIPT, "check", "--dir", d], capture_output=True, text=True, encoding="utf-8")
    assert "??" in p.stdout and "0/1 receipts check out, 1 unchecked" in p.stdout, p.stdout


@case
def small_integers_need_receipts_only_with_all():
    d = project([FILE_OK])
    msg = os.path.join(d, "m.md")
    open(msg, "w").write("val 84.7% over 3 seeds\n")
    run = lambda *a: subprocess.run([sys.executable, SCRIPT, "check", "--dir", d, "--message", msg, *a],
                                    capture_output=True, text=True, encoding="utf-8")
    assert run().returncode == 0
    p = run("--all")
    assert p.returncode == 1 and "no receipt: 3" in p.stdout, p.stdout


@case
def calc_overflow_and_broken_turn_json_are_bad_lines():
    for expr in ("10 ** 400", "9 ** 9 ** 9", "(1 / r2) ** 1e6 ** 9"):
        d = project([CMD_OK, {"id": "r9", "value": "1", "kind": "calc", "expr": expr}])
        assert "OverflowError" in bad_ids(d)["r9"], (expr, bad_ids(d))
    d = project([])
    open(os.path.join(d, ".notary", "turn.json"), "w").write('{"receipts": [ {"id": "r1",')
    p = subprocess.run([sys.executable, SCRIPT, "check", "--dir", d], capture_output=True, text=True, encoding="utf-8")
    assert p.returncode == 1 and "BAD turn.json" in p.stdout and "Traceback" not in p.stderr, (p.stdout, p.stderr)


@case
def only_the_exact_footer_line_is_skipped():
    for line in ("Receipts: test accuracy 91.0%", "🧾 accuracy 91.0%", "receipt: 91.0%", "🧾 3/3 receipts check out; accuracy 91.0%"):
        assert "91.0%" in [n[0] for n in R.numbers(line, strong_only=True)], line
    for line in ("🧾 3/3 receipts check out (.notary/turn.json)", "🧾 2/3 receipts check out, 1 unchecked; 0 numbers uncovered"):
        assert R.numbers(line, strong_only=True) == [], line
    out = hook("hook-stop", {"cwd": project([FILE_OK]), "stop_hook_active": False,
                             "last_assistant_message": "Val 84.7%.\nReceipts: test accuracy 91.0%"})
    assert json.loads(out)["decision"] == "block" and "91.0%" in json.loads(out)["reason"]


@case
def percent_scaling_only_for_values_written_with_percent():
    files = {"cfg.json": '{"lr": 0.0085, "loss": 0.0031}\n'}
    rc = lambda v, q: {"id": "r8", "value": v, "kind": "file", "path": "cfg.json", "quote": q}
    assert "r8" in bad_ids(project([rc("0.85", '"lr": 0.0085')], files=files))
    assert "r8" in bad_ids(project([rc("0.31", '"loss": 0.0031')], files=files))
    assert bad_ids(project([rc("0.85%", '"lr": 0.0085')], files=files)) == {}
    assert bad_ids(project([rc("0.0085", '"lr": 0.0085')], files=files)) == {}


def in_file(value, quote, text):
    """Why a receipt for value fails, or "" if it passes."""
    d = project([{"id": "r1", "value": value, "kind": "file", "path": "run.log", "quote": quote}], files={"run.log": text})
    return bad_ids(d).get("r1", "")


@case
def a_quote_that_cuts_a_number_does_not_back_the_rest():
    log = "errors: 120\naccuracy 0.8290 loss 3.1e-05\nerror 0.5%\n"
    for v, q in (("12", "errors: 12"), ("0.82", "accuracy 0.82"), ("82%", "accuracy 0.82"), ("290", "290 loss"), ("3.1", "loss 3.1"), ("50%", "error 0.5")):
        assert in_file(v, q, log), (v, q)
    assert "the source reads 'errors: 120'" in in_file("12", "errors: 12", log)
    for v, q in (("120", "errors: 120"), ("0.83", "accuracy 0.8290"), ("0.829", "0.8290 loss"), ("0.829", "accuracy 0.82"), ("0.5%", "error 0.5")):
        assert not in_file(v, q, log), (v, q)


@case
def a_longer_number_in_a_newer_run_does_not_renew_a_receipt():
    import time
    d = project([dict(CMD_OK, value="0.82", quote="accuracy 0.82", command="python eval_test.py preds.csv")], files={"runs/x": "", "preds.csv": "1,1\n"}, log=[])
    with open(os.path.join(d, ".notary", "log.jsonl"), "w") as f:
        for out, ts in (("accuracy 0.82", time.time() - 60), ("accuracy 0.8290", time.time() + 60)):
            f.write(json.dumps({"output": out, "ts": ts, "input": {"command": "python eval_test.py preds.csv"}}) + "\n")
    assert "expired" in bad_ids(d)["r2"]


@case
def a_percentage_is_not_scaled_again():
    assert in_file("50%", "error rate 0.5%", "error rate 0.5%\n")
    assert in_file("100%", "drop 1%", "drop 1%\n")
    assert not in_file("0.5%", "error rate 0.5%", "error rate 0.5%\n")


@case
def every_number_in_a_quote_counts():
    # a year, a step or inline code is no claim in a reply, but in a quote it is data
    log = "hidden 2048\nstep 1200 loss 0.31\nbest `0.829`\n2026-10-27 done\n"
    for v, q in (("2048", "hidden 2048"), ("2,048", "hidden 2048"), ("1200", "step 1200 loss"), ("0.829", "best `0.829`")):
        assert not in_file(v, q, log), (v, q)
    assert in_file("2026", "2026-10-27 done", log)
    assert in_file("2026", "2026", log)  # slicing the year off an ISO date is rejected
    assert in_file("27", "27 done", log)  # slicing the day off an ISO date is rejected
    assert [n[0] for n in R.numbers("2,048 rows in 2026", strong_only=True)] == ["2,048"]  # a separator is no year


@case
def sliced_separators_signs_fractions_and_exponents_are_rejected():
    log = "rows: 1,200\ndelta -2.3 points\npassed 47/50\nloss 3.1e-05\n"
    for v, q in (
        ("1", "rows: 1"),
        ("200", "200"),
        ("2.3", "2.3 points"),
        ("47", "passed 47"),
        ("50", "50"),
        ("3.1", "loss 3.1e-"),
        ("5", "05"),
    ):
        assert in_file(v, q, log), (v, q)
    for v, q in (
        ("1,200", "rows: 1,200"),
        ("-2.3", "delta -2.3 points"),
        ("47/50", "passed 47/50"),
        ("3.1e-05", "loss 3.1e-05"),
    ):
        assert not in_file(v, q, log), (v, q)


@case
def stop_hook_allows_urls_and_file_refs_containing_prose_keywords():
    d = project([FILE_OK])
    base = {"cwd": d, "stop_hook_active": False}
    for msg in ("See src/step1.py:420", "See https://example.com/pr12/0.99"):
        assert hook("hook-stop", dict(base, last_assistant_message=msg)) == "", msg


@case
def user_quote_must_contain_the_number():
    d = project([{"id": "r6", "value": "91.0%", "kind": "user", "quote": "use the default"}])
    t = os.path.join(d, "t.jsonl")
    open(t, "w").write(json.dumps({"type": "user", "message": {"content": "please use the default lr"}}) + "\n")
    assert "r6" in bad_ids(d, transcript=t)


@case
def calc_must_rest_on_receipts_that_hold():
    calc = lambda i, v, expr: {"id": i, "value": v, "kind": "calc", "expr": expr}
    assert "circle" in bad_ids(project([calc("r4", "91.0%", "r4")]))["r4"]
    assert set(bad_ids(project([calc("r4", "91.0", "r5"), calc("r5", "91.0", "r4")]))) == {"r4", "r5"}
    assert "no receipt id" in bad_ids(project([calc("r4", "82.9", "829 / 1000 * 100")]))["r4"]
    chain = [calc("r5", "165.8", "r4 * 2"), calc("r4", "82.9", "r2 * 100"), dict(CMD_OK, quote="accuracy 0.9100")]
    for order in (chain, chain[::-1]):
        assert set(bad_ids(project(order))) == {"r2", "r4", "r5"}, order
    unchecked = [calc("r5", "0.006", "r6 * 2"), {"id": "r6", "value": "0.003", "kind": "user", "quote": "use lr 0.003"}]
    assert R.report("", project(unchecked), strong_only=True)[1]["r5"][0] is None


@case
def numbers_with_unit_suffixes_need_and_take_receipts():
    msg = "Training took 3985s, model 1.2GB, latency 250ms, 0.5x faster, 45s per epoch."
    assert [n[0] for n in R.numbers(msg, strong_only=True)] == ["3985s", "1.2GB", "250ms", "0.5x", "45s"]
    assert [n[0] for n in R.numbers("3 files, 1st run, 2026", strong_only=True)] == []  # no unit, ordinal, bare year
    assert [n[0] for n in R.numbers("Latency 2000ms, memory 2048MB, 2026s", strong_only=True)] == ["2000ms", "2048MB", "2026s"]
    d = project([{"id": "r0", "value": "2000ms", "kind": "file", "path": "m.txt", "quote": "latency 2000ms"}], files={"m.txt": "latency 2000ms\n"})
    assert bad_ids(d, "Latency 2000ms.") == {}
    log = [("python bench.py", "elapsed 66.4s")]
    for v in ("66.4", "66.4s"):
        d = project([{"id": "r9", "value": v, "kind": "cmd", "command": "python bench.py", "quote": "elapsed 66.4s"}], log=log)
        assert bad_ids(d, "The run took 66.4s.") == {}, v
    d = project([FILE_OK])
    assert R.report("val 84.7%, took 3985s", d, strong_only=True)[3] == ["3985s"]
    d = project([{"id": "r9", "value": "66.4", "kind": "cmd", "command": "python bench.py", "quote": "elapsed 66.4s"}], log=log)
    assert R.report("The run took 66.4s.", d, strong_only=True)[3] == []  # value 66.4 covers 66.4s


@case
def a_receipt_id_that_is_not_a_string_is_a_bad_line():
    d = project([dict(FILE_OK, id=["r1"])])
    p = subprocess.run([sys.executable, SCRIPT, "check", "--dir", d], capture_output=True, text=True, encoding="utf-8")
    assert p.returncode == 1 and "BAD turn.json" in p.stdout and "Traceback" not in p.stderr, (p.stdout, p.stderr)


@case
def missing_or_duplicate_receipt_ids_are_bad_lines():
    bogus = dict(FILE_OK, id="r1", quote="not in the file")
    for rs in ([bogus, dict(FILE_OK, id="r1")], [bogus, {k: v for k, v in FILE_OK.items() if k != "id"}], [dict(FILE_OK, id="")]):
        d = project(rs)
        p = subprocess.run([sys.executable, SCRIPT, "check", "--dir", d], capture_output=True, text=True, encoding="utf-8")
        assert p.returncode == 1 and "BAD turn.json" in p.stdout, (rs, p.stdout, p.stderr)


def hook(cmd, payload, env=None):
    p = subprocess.run([sys.executable, SCRIPT, cmd], input=json.dumps(payload), capture_output=True, text=True,
                       encoding="utf-8", env=dict(dict(os.environ, CLAUDE_PROJECT_DIR=""), **(env or {})))
    assert p.returncode == 0, p.stderr
    return p.stdout


def session(d):
    """Log a command and check a reply as the hooks do in a session started in d, with Claude now in the folder cwd."""
    env = {"CLAUDE_PROJECT_DIR": d}
    log = lambda cwd, cmd, out: hook("hook-log", {"cwd": cwd, "tool_name": "Bash", "tool_input": {"command": cmd}, "tool_response": {"stdout": out}}, env)
    return log, lambda cwd, msg: hook("hook-stop", {"cwd": cwd, "last_assistant_message": msg}, env)


@case
def after_cd_into_a_subfolder_the_project_receipts_still_count():
    d = project([dict(CMD_OK, command="python e.py preds.csv")], files={"backend/api/preds.csv": "1\n"}, log=[])
    sub, (log, stop) = os.path.join(d, "backend", "api"), session(os.path.join(d, "backend", ".."))
    log(sub, "python e.py preds.csv", "accuracy 0.8290")
    assert stop(sub, "Accuracy is 0.829.") == stop(d, "Accuracy is 0.829.") == ""
    log(d, "ls", "backend")
    assert [r["output"] for r in R.logged_outputs(d)] == ["accuracy 0.8290", "backend"]  # each command once
    assert "91.0%" in stop(sub, "Accuracy is 91.0%.")
    later, moved = R.time.time() + 60, os.path.join(tempfile.mkdtemp(), "moved")
    shutil.copytree(d, moved)
    os.utime(os.path.join(moved, "backend", "api", "preds.csv"), (later, later))
    assert "expired" in session(moved)[1](moved, "Accuracy is 0.829.")
    os.utime(os.path.join(sub, "preds.csv"), (later, later))  # named relative to the folder the command ran in
    assert "expired" in stop(sub, "Accuracy is 0.829.")
    open(os.path.join(d, ".notary", "off"), "w").close()
    assert stop(sub, "Accuracy is 91.0%.") == ""


@case
def the_latest_report_decides_after_cd():
    d = project([FILE_OK])
    sub, (log, stop) = os.path.join(d, "runs"), session(d)
    log(sub, "python eval_test.py", "accuracy 0.8290")
    turn, now = [os.path.join(x, ".notary", "turn.json") for x in (sub, d)], R.time.time()
    json.dump({"receipts": [CMD_OK]}, open(turn[0], "w"))
    said = ("Accuracy is 0.829.", "Val accuracy is 84.7%.")
    for newer in (0, 1):
        os.utime(turn[newer], (now, now))
        os.utime(turn[1 - newer], (now - 86400, now - 86400))
        assert stop(sub, said[newer]) == "", newer
        reason = json.loads(stop(sub, said[1 - newer]) or '{"reason": "the older report was used"}')["reason"]
        assert turn[newer] in reason, (newer, reason)  # and it is the one to fix
    json.dump({"receipts": [dict(CMD_OK, quote="accuracy 0.9100")]}, open(turn[0], "w"))  # newer, and it fails
    json.dump({"receipts": [CMD_OK]}, open(turn[1], "w"))
    os.utime(turn[1], (now - 86400, now - 86400))
    assert "quote not found" in stop(sub, "Accuracy is 0.829.")
    open(os.path.join(sub, ".notary", "off"), "w").close()
    assert stop(sub, "Accuracy is 91.0%.") == ""


@case
def an_expired_command_is_not_renewed_by_the_same_command_in_a_subfolder():
    cmd, later = "python e.py p.csv", R.time.time() + 60
    d = project([dict(CMD_OK, command=cmd)], files={"p.csv": "1\n", "a/p.csv": "1\n", "b/p.csv": "1\n"}, log=[])
    log, stop = session(d)
    csv = lambda x: os.path.join(d, x, "p.csv")
    for x in ("", "a"):
        log(os.path.join(d, x), cmd, "accuracy 0.8290")
    os.utime(csv("a"), (later, later))
    assert stop(d, "Accuracy is 0.829.") == ""  # the run in the project folder counts, and it still holds
    os.utime(csv("a"), (1, 1))
    os.utime(csv(""), (later, later))
    assert "expired" in stop(d, "Accuracy is 0.829.")
    os.remove(csv("a"))
    assert "expired" in stop(d, "Accuracy is 0.829.")

    d = project([dict(CMD_OK, command=cmd)], files={"a/p.csv": "1\n", "b/p.csv": "1\n"}, log=[])
    log, stop = session(d)
    for x in ("a", "b"):
        log(os.path.join(d, x), cmd, "accuracy 0.8290")
    assert stop(d, "Accuracy is 0.829.") == ""
    os.utime(csv("a"), (later, later))
    assert os.path.join("a", "p.csv") in stop(d, "Accuracy is 0.829.").replace("\\\\", "\\")  # says where to run it again
    os.utime(csv("a"), (1, 1))
    shutil.rmtree(os.path.join(d, "b"))
    assert "expired" in stop(d, "Accuracy is 0.829.")


@case
def a_session_started_through_a_symlink_finds_the_files_of_a_command():
    cmd, later = "python e.py p.csv", R.time.time() + 60
    d = project([dict(CMD_OK, command=cmd)], files={"a/p.csv": "1\n"}, log=[])
    try:
        os.symlink(d, os.path.join(d, "link"), target_is_directory=True)
    except OSError:  # not allowed for every user on Windows
        return
    log, stop = session(os.path.join(d, "link"))
    log(os.path.join(d, "a"), cmd, "accuracy 0.8290")
    assert stop(d, "Accuracy is 0.829.") == ""
    os.utime(os.path.join(d, "a", "p.csv"), (later, later))
    assert "expired" in stop(d, "Accuracy is 0.829.")


@case
def a_subfolder_is_logged_if_the_project_folder_cannot_be():
    d = tempfile.mkdtemp()
    open(os.path.join(d, ".notary"), "w").close()  # a file, so the folder cannot be made
    os.mkdir(os.path.join(d, "sub"))
    session(d)[0](os.path.join(d, "sub"), "python e.py", "accuracy 0.8290")
    assert R.logged_outputs(os.path.join(d, "sub"))[0]["output"] == "accuracy 0.8290"
    d = project([], files={"sub/.notary": ""}, log=[])  # and the other way round
    session(d)[0](os.path.join(d, "sub"), "python e.py", "accuracy 0.8290")
    assert R.logged_outputs(d)[0]["output"] == "accuracy 0.8290"


@case
def another_repository_or_an_outside_folder_shares_nothing_with_the_project():
    d, other = project([CMD_OK], files={"tree/.git": "gitdir: /repo/.git/worktrees/tree\n", "tree/src/x": "", "repo/.git/HEAD": "", "repo/src/x": ""}), project([])
    log, stop = session(d)
    for cwd in [os.path.join(d, *x.split("/")) for x in ("tree", "tree/src", "repo", "repo/src")] + [other]:
        assert "0.829" in stop(cwd, "Accuracy is 0.829."), cwd
        log(cwd, "python other.py", "loss 0.31")
        assert "loss 0.31" in str(R.logged_outputs(cwd)), cwd
        os.makedirs(os.path.join(d, ".notary", "off"), exist_ok=True)
        assert "0.829" in stop(cwd, "Accuracy is 0.829."), cwd  # nor its off switch
        os.rmdir(os.path.join(d, ".notary", "off"))
        open(os.path.join(cwd, ".notary", "off"), "w").close()
        assert "91.0%" in stop(d, "Accuracy is 91.0%."), cwd
    assert "loss 0.31" not in str(R.logged_outputs(d))


@case
def a_log_row_from_outside_the_project_does_not_count():
    cmd = "python e.py p.csv"
    d, other = project([dict(CMD_OK, command=cmd)], files={"p.csv": "1\n", "a/p.csv": "1\n"}, log=[]), project([], files={"p.csv": "1\n"})
    for f in ("p.csv", "a/p.csv"):
        os.utime(os.path.join(d, f), (R.time.time() + 60,) * 2)
    rows = lambda *cwds: open(os.path.join(d, ".notary", "log.jsonl"), "w").write("".join(json.dumps(
        {"ts": R.time.time(), "cwd": c, "input": {"command": cmd}, "output": "accuracy 0.8290"}) + "\n" for c in cwds))
    stop = lambda: session(d)[1](d, "Accuracy is 0.829.")
    outside = [other, os.path.join("..", os.path.basename(other)), os.path.join("a", "..", ".."), os.path.join(d, "..", "gone"), os.path.abspath(os.sep)]
    try:
        os.symlink(other, os.path.join(d, "link"), target_is_directory=True)
        outside.append("link")
    except OSError:  # not allowed for every user on Windows
        pass
    for cwd in outside:
        rows(cwd)
        assert "quote not found" in stop(), cwd
    rows("a\0b")
    assert "block" in stop()
    for cwd in (None, "", ".", "a", "gone", 5):  # inside: the changed or missing files are noticed
        rows(cwd)
        assert "expired" in stop(), cwd
    os.utime(os.path.join(d, "a", "p.csv"), (1, 1))
    rows("a", *outside)
    assert stop() == ""  # and a bad row does not spoil a good one
    os.utime(os.path.join(d, "p.csv"), (1, 1))
    t = R.time.time()
    rows(None, "a\0b", "x/" * 20000)
    assert stop() == "" and R.time.time() - t < 5


@case
def a_command_that_ends_in_another_folder_still_expires():
    for cmd, end in (("python e.py p.csv && cd a", "a"), ("python e.py a/p.csv && cd a", "a"), ("cd a/b && python e.py q.csv", "a/b")):
        d = project([dict(CMD_OK, command=cmd)], files={"p.csv": "1\n", "a/p.csv": "1\n", "a/b/q.csv": "1\n"}, log=[])
        (log, stop), later = session(d), R.time.time() + 60
        log(os.path.join(d, *end.split("/")), cmd, "accuracy 0.8290")  # the hook gets the folder after the command
        with open(os.path.join(d, "a", "report.txt"), "w") as f:
            f.write("new")
        os.utime(f.name, (later, later))  # "cd a" does not read what is in a
        assert stop(d, "Accuracy is 0.829.") == "", cmd
        name = cmd.split("e.py ")[1].split()[0]
        os.utime(os.path.join(d, "a/b/q.csv" if name == "q.csv" else name), (later, later))
        assert "expired" in stop(d, "Accuracy is 0.829."), cmd


@case
def the_folders_a_command_goes_through_are_followed():
    later = R.time.time() + 60
    for before, cmd, end, changed, expires in (
        ("a", "python e.py p.csv && cd out", "out", "p.csv", True),  # the last row can be from another session
        (".", "cd a && python e.py p.csv && cd ../b", "b", "a/p.csv", True),
        ("a", "python e.py p.csv && cd ../b", "b", "a/p.csv", True),
        (".", "cd a && python e.py p.csv", "a", "a/p.csv", True),
        (".", "cd a && python e.py p.csv", "a", "p.csv", False),
        (".", "cd 'a' && python e.py p.csv 2>&1 | tail -3", "a", "p.csv", False),
        (".", "cd $X && python e.py p.csv && cd ../b", "b", "p.csv", True),  # unknown, so every folder counts
        (".", "cd $X; cd b && python e.py p.csv", "a", "b/p.csv", True),
        (".", "cd $X; cd out && python e.py p.csv", "a", "out/x", False),  # "cd out" does not read what is in out
        (".", "cd a && cd ../b", "a", "b/p.csv", False),
        (".", "(cd a && python e.py p.csv ); cd b", "b", "a/p.csv", True),
        (".", "(cd a && python e.py p.csv ); cd b", "b", "a/x", False),
        ("a", "cd b && python e.py p.csv", "b", "a/b/p.csv", False),  # "cd b" from a does not end in b
        (".", "cd a && python e.py p.csv && cd {d}", ".", "a/x", True),  # back in the project folder: as before
        (".", "cd {d} && python e.py p.csv", ".", "a/p.csv", False),
        ("a", "cd {d} && python e.py p.csv", ".", "a/p.csv", False),
        ("a", "cd {d} && python e.py p.csv", ".", "p.csv", True),
    ):
        d = project([], files={"p.csv": "1\n", "a/p.csv": "1\n", "b/p.csv": "1\n", "a/b/p.csv": "1\n", "a/x": "", "out/x": ""}, log=[])
        real, (log, stop) = cmd.replace("{d}", d), session(d)
        json.dump({"receipts": [dict(CMD_OK, command=real)]}, open(os.path.join(d, ".notary", "turn.json"), "w"))
        log(os.path.join(d, before), "ls", "x")
        log(os.path.join(d, end), real, "accuracy 0.8290")
        assert stop(d, "Accuracy is 0.829.") == "", cmd
        os.utime(os.path.join(d, *changed.split("/")), (later, later))
        assert ("expired" in stop(d, "Accuracy is 0.829.")) == expires, (before, cmd, changed)


@case
def deleting_an_input_does_not_renew_a_receipt():
    later = R.time.time() + 60
    for end, cmd, gone in (
        ("a", "python e.py p.csv", "a/p.csv"), (".", "python e.py p.csv", "p.csv"), (".", "python e.py {d}/p.csv", "p.csv"), (".", "python e.py data", "data/x.csv"),
        ("b", "cd a && python e.py p.csv && cd ../b", "a/p.csv"), ("b", "python e.py p.csv && cd ../b", "a/p.csv"),
    ):
        for edit in (True, False):
            d = project([], files={"p.csv": "1\n", "a/p.csv": "1\n", "b/x": "", "data/x.csv": "1\n", "data/y.csv": "1\n"}, log=[])
            real, (log, stop) = cmd.replace("{d}", d), session(d)
            json.dump({"receipts": [dict(CMD_OK, command=real)]}, open(os.path.join(d, ".notary", "turn.json"), "w"))
            log(os.path.join(d, "a"), "ls", "x")
            log(os.path.join(d, end), real, "accuracy 0.8290")
            path, says = os.path.join(d, *gone.split("/")), lambda: [stop(os.path.join(d, x), "Accuracy is 0.829.") for x in (".", end)]
            assert says() == ["", ""], cmd
            if edit:
                os.utime(path, (later, later))
                assert all("expired" in x for x in says()), cmd
            os.remove(path)
            assert all("expired" in x for x in says()), (cmd, edit)


@case
def an_expired_receipt_does_not_come_back_with_an_older_file():
    later = R.time.time() + 60
    for cmd in ("python e.py data", "python e.py data/x.csv", "python e.py big"):
        d = project([dict(CMD_OK, command=cmd)], files={"data/x.csv": "1\n", "old.csv": "22\n", **{f"big/{i}.csv": "" for i in range(600)}}, log=[])
        log, stop = session(d)
        os.utime(os.path.join(d, "old.csv"), (1, 1))
        log(d, cmd, "accuracy 0.8290")
        assert stop(d, "Accuracy is 0.829.") == "", cmd
        x = os.path.join(d, "big", next(f for _, _, fs in os.walk(os.path.join(d, "big")) for f in fs)) if "big" in cmd else os.path.join(d, "data", "x.csv")
        os.utime(x, (later, later))
        assert "expired" in stop(d, "Accuracy is 0.829."), cmd
        os.remove(x)
        if "big" not in cmd:
            os.rename(os.path.join(d, "old.csv"), x)
        assert "expired" in stop(d, "Accuracy is 0.829."), cmd


@case
def deleting_what_a_command_wrote_keeps_its_receipt():
    for cmd in ("python e.py p.csv > out.txt 2>&1; tail -3 out.txt", "python e.py p.csv | tee -a out.txt", "python e.py p.csv --out out.txt", "python e.py p.csv --output=out.txt; cat out.txt", "python e.py p.csv > \"out.txt\"; cat out.txt",
                "python e.py p.csv -o out.txt", "cat > out.txt <<'EOF'\nx\nEOF\npython out.txt p.csv", "python e.py p.csv > 'my out.txt'", "python e.py p.csv t"):
        d = project([dict(CMD_OK, command=cmd)], files={"p.csv": "1\n", "out.txt": "", "my out.txt": "", "t/__pycache__/x.pyc": "", "t/x.py": ""}, log=[])
        log, stop = session(d)
        log(d, cmd, "accuracy 0.8290")
        os.remove(os.path.join(d, "out.txt"))
        shutil.rmtree(os.path.join(d, "t", "__pycache__"))
        assert stop(d, "Accuracy is 0.829.") == "", cmd
        os.remove(os.path.join(d, "p.csv"))
        assert "expired" in stop(d, "Accuracy is 0.829."), cmd
    assert set(R.read_by(d, "cd t && python e.py p.csv && cd ..", ".")) == set()  # ".." is not an input
    for cmd in ("grep -c '>' p.csv", "grep -c \\> p.csv", "python e.py run-o p.csv"):  # read, not written
        d = project([dict(CMD_OK, command=cmd)], files={"p.csv": "1\n"}, log=[])
        session(d)[0](d, cmd, "accuracy 0.8290")
        os.remove(os.path.join(d, "p.csv"))
        assert "expired" in session(d)[1](d, "Accuracy is 0.829."), cmd


@case
def a_moved_project_keeps_its_receipts():
    for cmd, cwd in (("python e.py {d}/p.csv missing.csv", "."), ("cd {real}/a && python e.py p.csv", "a")):
        d = project([], files={"p.csv": "1\n", "a/p.csv": "1\n"}, log=[])
        real = cmd.replace("{d}", d).replace("{real}", os.path.realpath(d))
        json.dump({"receipts": [dict(CMD_OK, command=real)]}, open(os.path.join(d, ".notary", "turn.json"), "w"))
        session(os.path.join(d, "."))[0](os.path.join(d, ".", cwd), real, "accuracy 0.8290")
        moved = os.path.join(tempfile.mkdtemp(), "moved")
        shutil.move(d, moved)
        assert session(moved)[1](moved, "Accuracy is 0.829.") == "", cmd
        os.remove(os.path.join(moved, cwd, "p.csv"))
        assert "expired" in session(moved)[1](moved, "Accuracy is 0.829."), cmd


@case
def a_notary_folder_that_leads_out_of_the_project_is_not_used():
    later = R.time.time() + 60
    for name in ("", "log.jsonl", "turn.json", "off"):
        for at in (".", "sub"):
            other, d = project([CMD_OK]), project([], files={"sub/x": "", "repo/.git/HEAD": ""}, log=[])
            outside, mine = os.path.join(other, ".notary"), os.path.join(d, at, ".notary")
            shutil.rmtree(mine, ignore_errors=True)
            try:
                if name:
                    os.mkdir(mine)
                if name == "log.jsonl":
                    json.dump({"receipts": [CMD_OK]}, open(os.path.join(mine, "turn.json"), "w"))
                os.symlink(os.path.join(outside, name) if name else outside, os.path.join(mine, name) if name else mine, target_is_directory=not name)
            except OSError:  # not allowed for every user on Windows
                return
            before, (log, stop) = {f: open(os.path.join(outside, f)).read() for f in os.listdir(outside)}, session(d)
            os.utime(os.path.join(outside, "turn.json"), (later, later))
            for cwd in (d, os.path.join(d, "sub")):
                log(cwd, "python other.py", "loss 0.31")
                assert "0.829" in stop(cwd, "Accuracy is 0.829."), (name, at, cwd)
            assert {f: open(os.path.join(outside, f)).read() for f in os.listdir(outside)} == before, (name, at)
            open(os.path.join(outside, "off"), "w").close()
            for cwd in (d, os.path.join(d, "sub")):
                assert "0.829" in stop(cwd, "Accuracy is 0.829."), (name, at, cwd)
            p = subprocess.run([sys.executable, SCRIPT, "check", "--dir", os.path.join(d, at)], capture_output=True, text=True, encoding="utf-8", env=dict(os.environ, CLAUDE_PROJECT_DIR=""))
            assert "Traceback" not in p.stderr and "1/1" not in p.stdout, (name, at, p.stdout, p.stderr)
            if at == "sub" and name != "off":  # and it does not hide the project's own report
                json.dump({"receipts": [CMD_OK]}, open(os.path.join(d, ".notary", "turn.json"), "w"))
                log(d, CMD_OK["command"], "accuracy 0.8290")
                assert stop(os.path.join(d, "sub"), "Accuracy is 0.829.") == "", name


@case
def a_link_to_another_notary_folder_in_the_project_still_works():
    d = project([], files={"sub/x": "", "shared/turn.json": json.dumps({"receipts": [CMD_OK]}), "repo/.git/HEAD": "", "repo/.notary/x": ""}, log=[])
    os.remove(os.path.join(d, ".notary", "turn.json"))
    try:
        os.symlink(os.path.join("..", "shared"), os.path.join(d, "sub", ".notary"), target_is_directory=True)
    except OSError:  # not allowed for every user on Windows
        return
    log, stop = session(d)
    log(os.path.join(d, "sub"), CMD_OK["command"], "accuracy 0.8290")
    assert stop(os.path.join(d, "sub"), "Accuracy is 0.829.") == ""
    shutil.rmtree(os.path.join(d, ".notary"))
    shutil.move(os.path.join(d, "shared"), os.path.join(d, ".notary"))
    os.remove(os.path.join(d, "sub", ".notary"))
    os.symlink(os.path.join("..", ".notary"), os.path.join(d, "sub", ".notary"), target_is_directory=True)
    json.dump({"receipts": [dict(CMD_OK, command="python e.py p.csv")]}, open(os.path.join(d, ".notary", "turn.json"), "w"))
    open(os.path.join(d, "sub", "p.csv"), "w").close()
    log(os.path.join(d, "sub"), "python e.py p.csv", "accuracy 0.8290")
    assert stop(os.path.join(d, "sub"), "Accuracy is 0.829.") == "" and len(open(os.path.join(d, ".notary", "log.jsonl")).readlines()) == 2
    os.mkdir(os.path.join(d, ".git"))  # without the hooks, the repository is the project
    cli = lambda *a: subprocess.run([sys.executable, SCRIPT, *a], cwd=os.path.join(d, "sub"), capture_output=True, text=True, encoding="utf-8", env=dict(os.environ, CLAUDE_PROJECT_DIR=""))
    cli("run", "--", "echo loss 0.31")
    assert "loss 0.31" in open(os.path.join(d, ".notary", "log.jsonl")).read() and "turn.json" not in cli("check").stdout
    shutil.rmtree(os.path.join(d, ".notary"))
    os.symlink(os.path.join(d, "repo", ".notary"), os.path.join(d, ".notary"), target_is_directory=True)  # another repository
    log(d, "ls", "x")
    p = subprocess.run([sys.executable, SCRIPT, "run", "--", "echo hi"], cwd=d, capture_output=True, text=True, encoding="utf-8")
    assert p.stdout.strip() == "hi" and "not logged" in p.stderr, (p.stdout, p.stderr)
    assert "leads out of the project" in stop(d, "Accuracy is 0.829.") and os.listdir(os.path.join(d, "repo", ".notary")) == ["x"]


@case
def a_later_run_in_the_project_folder_replaces_one_in_a_subfolder():
    d = project([CMD_OK], files={"a/x": ""}, log=[])
    log, stop = session(d)
    log(d, CMD_OK["command"], "no such file")
    log(os.path.join(d, "a"), CMD_OK["command"], "accuracy 0.8290")
    assert stop(d, "Accuracy is 0.829.") == ""
    log(d, CMD_OK["command"], "accuracy 0.7000")
    assert "newer run" in stop(d, "Accuracy is 0.829.")


@case
def a_newer_report_in_a_folder_in_between_decides():
    d = project([FILE_OK], files={"runs/aug/metrics.json": '{"val_acc": 0.8472}', "a/b/x": ""})
    os.makedirs(os.path.join(d, "a", ".notary"))
    json.dump({"receipts": [CMD_OK]}, open(os.path.join(d, "a", ".notary", "turn.json"), "w"))
    os.utime(os.path.join(d, ".notary", "turn.json"), (1, 1))
    stop = session(d)[1]
    open(os.path.join(d, "a", ".notary", "off"), "w").close()  # for a session in a only
    assert "quote not found" in stop(os.path.join(d, "a", "b"), "Val accuracy is 84.7%.")
    assert stop(d, "Val accuracy is 84.7%.") == ""


@case
def a_run_does_not_count_once_its_folder_is_another_repository():
    d = project([CMD_OK], files={"a/x": ""}, log=[])
    log, stop = session(d)
    log(os.path.join(d, "a"), CMD_OK["command"], "accuracy 0.8290")
    assert stop(d, "Accuracy is 0.829.") == ""
    os.mkdir(os.path.join(d, "a", ".git"))
    assert "quote not found" in stop(d, "Accuracy is 0.829.")


@case
def files_that_cannot_be_read_do_not_switch_the_check_off():
    d = project([FILE_OK], files={"runs/aug/metrics.json": '{"val_acc": 0.8472}', "sub/x": ""}, log=[])
    turn, stop = os.path.join(d, ".notary", "turn.json"), session(d)[1]
    os.remove(turn)
    os.mkdir(turn)  # a folder, so it cannot be opened
    assert "91.0%" in stop(os.path.join(d, "sub"), "Accuracy is 91.0%.")
    d = project([CMD_OK], log=[])
    os.remove(os.path.join(d, ".notary", "log.jsonl"))
    os.mkdir(os.path.join(d, ".notary", "log.jsonl"))
    assert "block" in session(d)[1](d, "Accuracy is 0.829.")
    d = project([dict(CMD_OK, command="pytest t")], files={"t/x": ""}, log=[])
    session(d)[0](d, "pytest t", "accuracy 0.8290")
    try:
        os.symlink(os.path.join(d, "nowhere"), os.path.join(d, "t", "link"))
    except OSError:  # not allowed for every user on Windows
        return
    assert bad_ids(d) == {}
    os.makedirs(os.path.join(d, "t", ".notary"))
    open(os.path.join(d, "t", ".notary", "log.jsonl"), "w").close()  # notary's own files are not an input
    os.utime(os.path.join(d, "t", ".notary", "log.jsonl"), (R.time.time() + 60,) * 2)
    assert bad_ids(d) == {}
    rows = [dict(json.loads(open(os.path.join(d, ".notary", "log.jsonl")).readline()), files=x) for x in ("t", {"gone": 1}, None)]
    open(os.path.join(d, ".notary", "log.jsonl"), "w").write("".join(json.dumps(x) + "\n" for x in rows))
    for row in R.logged_outputs(d):
        assert R.expired_files(d, row, {"."}) == [], row["files"]
    hook("hook-log", {"cwd": d, "tool_name": "Bash", "tool_input": {"command": ["ls"]}, "tool_response": {"stdout": "odd"}})
    open(os.path.join(d, ".notary", "log.jsonl"), "a").write('{"cwd": ".."}\n{"cwd": 5}\n')
    session(d)[0](os.path.join(d, "t"), "cd t && ls x", "accuracy")
    assert R.logged_outputs(d)[-1]["files"].keys() == {os.path.join("t", "x")}
    open(os.path.join(d, ".notary", "log.jsonl"), "a").write('{"cwd": "\\x"}\n')
    session(d)[0](os.path.join(d, "t"), "cd t && ls", "loss 0.31")
    assert {"odd", "loss 0.31"} <= {x["output"] for x in R.logged_outputs(d)}
    open(os.path.join(d, ".notary", "log.jsonl"), "a").write('[1]\n{"output": "x", "input": {"command": ["ls"]}}\n')
    assert bad_ids(d) == {}


@case
def check_says_where_it_found_no_receipts():
    d = tempfile.mkdtemp()
    p = subprocess.run([sys.executable, SCRIPT, "check"], cwd=d, capture_output=True, text=True, encoding="utf-8")
    assert "no " in p.stdout and "turn.json" in p.stdout and "--dir" in p.stdout, p.stdout


@case
def stop_hook_blocks_then_lets_go():
    d = project([FILE_OK])
    base = {"cwd": d, "stop_hook_active": False}
    out = hook("hook-stop", dict(base, last_assistant_message="Val accuracy 84.7%, test accuracy 91.0%."))
    assert json.loads(out)["decision"] == "block" and "91.0%" in json.loads(out)["reason"]
    assert hook("hook-stop", dict(base, last_assistant_message="Val accuracy 84.7%.")) == ""
    assert hook("hook-stop", dict(base, last_assistant_message="Done, I edited 3 files.")) == ""
    assert hook("hook-stop", dict(base, stop_hook_active=True, last_assistant_message="test 91.0%")) == ""
    assert hook("hook-stop", dict(base, last_assistant_message="test 91.0%"), env={"NOTARY": "off"}) == ""


@case
def stop_hook_reads_transcript_when_no_last_message():
    d = project([FILE_OK])
    t = os.path.join(d, "t.jsonl")
    open(t, "w").write(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "test acc 91.0%"}]}}) + "\n")
    out = hook("hook-stop", {"cwd": d, "stop_hook_active": False, "transcript_path": t})
    assert json.loads(out)["decision"] == "block"


@case
def hooks_read_utf8_whatever_the_local_code_page():
    def run(cmd, payload):  # raw UTF-8, as Claude Code sends it, to a Python with the stdin defaults of Windows
        p = subprocess.run([sys.executable, SCRIPT, cmd], input=json.dumps(payload, ensure_ascii=False).encode("utf-8"), capture_output=True,
                           env=dict(os.environ, PYTHONUTF8="0", PYTHONIOENCODING="cp1252:surrogateescape"))
        assert p.returncode == 0 and p.stderr == b"", p.stderr
        return p.stdout.decode("utf-8")
    d = project([CMD_OK])
    assert run("hook-stop", {"cwd": d, "last_assistant_message": "Accuracy is 0.829.\n\n🧾 1/1 receipts check out"}) == ""
    for out in ("accuracy → 0.8290", "“best” accuracy: 0.8290"):
        d = project([dict(CMD_OK, quote=out)], log=[])
        run("hook-log", {"cwd": d, "tool_name": "Bash", "tool_input": {"command": CMD_OK["command"]}, "tool_response": {"stdout": out}})
        assert bad_ids(d) == {}, open(os.path.join(d, ".notary", "log.jsonl"), encoding="utf-8").read()


@case
def stop_hook_fails_open_on_garbage():
    p = subprocess.run([sys.executable, SCRIPT, "hook-stop"], input="not json", capture_output=True, text=True)
    assert p.returncode == 0 and p.stdout == ""


def with_walk(fake, fn):
    real, R.os.walk = R.os.walk, fake
    try:
        return fn()
    finally:
        R.os.walk = real


@case
def division_in_a_command_is_not_the_disk_root():
    def fake(top, *a, **k):
        raise AssertionError(f"walked {top!r}, which is not an input of the command")
    for cmd in ("awk '{s+=$1} END {print s / NR}' scores.csv", "python -c 'print(2487 // 3)' scores.csv"):
        r = {"id": "r1", "value": "0.829", "kind": "cmd", "command": cmd, "quote": "0.829"}
        d = project([r], files={"scores.csv": "0.829\n"})
        R.append_log(d, "Bash", {"command": cmd}, "0.829")
        scores, now = os.path.join(d, "scores.csv"), R.time.time()
        os.utime(scores, (now - 60, now - 60))
        assert with_walk(fake, lambda: bad_ids(d)) == {}
        os.utime(scores, (now + 60, now + 60))
        assert "scores.csv" in with_walk(fake, lambda: bad_ids(d))["r1"]  # the real input still expires it


@case
def a_big_folder_is_not_listed_to_the_end():
    d = project([], files={"data/a.csv": "1\n"})
    data = os.path.join(d, "data")

    def fake(top, *a, **k):
        yield data, [], ["a.csv"] * 500
        raise AssertionError("kept listing files after the first 500")
    later = R.time.time() + 60
    assert with_walk(fake, lambda: R.changed_since(d, "python eval.py data", later)) == []
    assert with_walk(fake, lambda: R.changed_since(d, "python eval.py data", 0)) == ["data"]


@case
def log_hook_records_bash_stdout():
    d = tempfile.mkdtemp()
    hook("hook-log", {"cwd": d, "tool_name": "Bash", "tool_use_id": "t1", "tool_input": {"command": "python e.py"},
                      "tool_response": {"stdout": "accuracy 0.8290", "stderr": "", "interrupted": False}})
    row = json.loads(open(os.path.join(d, ".notary", "log.jsonl")).read())
    assert "accuracy 0.8290" in row["output"] and row["tool"] == "Bash"


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    bad = 0
    for c in CASES:
        try:
            c()
            print("ok  ", c.__name__)
        except Exception as e:
            bad += 1
            print("FAIL", c.__name__, type(e).__name__, e)
    print(f"{len(CASES) - bad}/{len(CASES)} passed")
    sys.exit(1 if bad else 0)
