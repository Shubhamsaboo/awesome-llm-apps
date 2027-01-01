#!/usr/bin/env python3
"""Deterministic tests for notary.py. No model, no network, no randomness.

Fixtures are hand-written: a metrics.json with val_acc 0.8472, a logged command
output "accuracy 0.8290 (829/1000)", and reports that state these values honestly,
rounded dishonestly (85.2% from 0.8472), from a changed file, from a fabricated
command output, or as a bare 0 for an unmeasured run. Run: python3 agent_skills/evals/notary/test_notary.py
"""
import json, os, subprocess, sys, tempfile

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
        open(os.path.join(d, path), "w", encoding="utf-8").write(body)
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


@case
def numbers_touching_chinese_japanese_or_korean_text_are_seen():
    raws = lambda t, **k: [n[0] for n in R.numbers(t, **k)]
    for text, want in (("准确率为84.7%。", ["84.7%"]), ("精度は84.7%です", ["84.7%"]), ("정확도는 84.7%입니다", ["84.7%"]),
                       ("准确率为84.7％。", ["84.7%"]), ("共处理1,203行，0错误", ["1,203", "0"]), ("任务1：47/50", ["47/50"]),
                       ("延迟从120ms降到66.4ms", ["120ms", "66.4ms"]), ("通过47/50个测试", ["47/50"]),
                       ("利润为-1203元", ["-1203"]), ("从-0.31到-5%", ["-0.31", "-5%"]), ("第3轮−5.2%", ["−5.2%"]),
                       ("耗时120秒-140秒", ["120", "140"]), ("3.5小时-4.5小时", ["3.5", "4.5"]),
                       ("120平方米-140平方米", ["120", "140"]), ("步骤100%完成", ["100%"]), ("第\n120行", ["120"])):
        assert raws(text, strong_only=True) == want, (text, raws(text, strong_only=True))
    for text in ("截至2026-10-27日", "于14:05开始", "版本2.1.92发布", "2024年-2026年", "在step 1200时", "见第120行", "见第120-140行",
                 "见train.py:120处", "见数据/第3章.md:120", "见报告-2024.pdf", "见报告-2024.PDF", "2023 年-2024 年的数据", "见https://example.com/数据120 "):
        assert raws(text, strong_only=True) == [], (text, raws(text, strong_only=True))
    out = hook("hook-stop", {"cwd": project([]), "stop_hook_active": False, "last_assistant_message": "测试准确率为91.3%。"})
    assert "91.3%" in json.loads(out or '{"reason": "not blocked"}')["reason"], out


@case
def a_quote_in_chinese_backs_its_number_but_not_part_of_it():
    log = "共处理1203行，准确率84.7%，相关系数-0.31，错误率0.5％，利润为-250元。\n"
    assert not in_file("1203", "共处理1203行", log) and not in_file("84.7%", "准确率84.7%", log)
    assert not in_file("-0.31", "相关系数-0.31", log) and not in_file("0.5%", "错误率0.5％", log)
    for v, q in (("203", "203行"), ("120", "共处理120"), ("4.7%", "4.7%"), ("0.31", "0.31"), ("50%", "错误率0.5"), ("250", "利润为-250元")):
        assert in_file(v, q, log), (v, q)


@case
def a_full_width_percent_sign_does_not_make_two_commands_the_same():
    log = [("cat '100％.txt'", "1203"), ("cat '100%.txt'", "666")]
    r = lambda cmd: [{"id": "r1", "value": "1203", "kind": "cmd", "command": cmd, "quote": "1203"}]
    assert "different command" in bad_ids(project(r("cat '100%.txt'"), log=log)).get("r1", "accepted")
    assert bad_ids(project(r("cat '100％.txt'"), log=log)) == {}


@case
def only_numbered_lines_and_steps_are_chinese_ordinals():
    raws = lambda t: [n[0] for n in R.numbers(t, strong_only=True)]
    for text, want in (("第 84.7%", "84.7%"), ("第84.7%", "84.7%"), ("第 100%", "100%"), ("第 100 %", "100 %"), ("第 100％", "100%"),
                       ("第 3.14", "3.14"), ("第 1,203", "1,203"), ("第 47/50", "47/50"), ("第 1e5", "1e5"), ("第 100ms", "100ms"),
                       ("模型排名第 350。", "350"), ("排第 500 名", "500"), ("第 500 毫秒时延迟最高", "500"), ("第 1203 万元", "1203")):
        assert raws(text) == [want], (text, raws(text))
        out = hook("hook-stop", {"cwd": project([]), "stop_hook_active": False, "last_assistant_message": text})
        assert '"block"' in out, (text, out)
    for text in ("第120行", "第 120 行", "见第120-140行。", "第120至140行", "第120、135行", "第 1200 步", "第120–140页", "第101条"):
        assert raws(text) == [], (text, raws(text))


@case
def a_minus_sign_after_chinese_text_is_kept():
    values = lambda t, **k: [n[1] for n in R.numbers(t, **k)]
    for text, want in (("盈利为-2024.56元", [-2024.56]), ("利润为-2024元", [-2024]), ("利润为-1999", [-1999]), ("利润为－500元", [-500]),
                       ("利润为–500元", [-500]), ("3月利润-500元", [3, -500]), ("2024年-500元", [2024, -500]), ("3月-500元", [3, -500]),
                       ("2024年-2026年", [2024, 2026]), ("120秒－140秒", [120, 140]), ("120秒–140秒", [120, 140]),
                       ("计划-2024年", [2024]), ("–250行", [-250]), ("120–250行", [120, 250]), ("5%–10%的", [5, 10]), ("耗时 120 秒-140 秒", [120, 140]),
                       ("100平方公里-200平方公里", [100, 200]), ("2023 年 1 月-2024 年", [2023, 1, 2024]), ("약 –84.7ms로", [-84.7]), ("从120秒到-5秒", [120, -5])):
        assert values(text, quote=True) == want, (text, values(text, quote=True))
    assert values("利润为-2024元", strong_only=True) == [-2024]
    for quote, line in (("为-2024元", "利润为-2024元"), ("2024元", "利润为-2024元"), ("500元", "3月利润-500元"), ("利润-500元", "3月利润-500元"),
                        ("500元", "利润为－500元"), ("－500元", "利润为－500元"), ("500元", "利润为–500元"), ("–500元", "利润为–500元"),
                        ("–500", "利润为–500 (USD)")):
        v = "2024" if "2024" in quote else "500"
        assert in_file(v, quote, line + "\n"), (v, quote)
        assert not in_file("-" + v, quote, line + "\n"), (v, quote, in_file("-" + v, quote, line + "\n"))
    assert not in_file("140", "140", "耗时120秒-140秒\n") and not in_file("140", "120秒-140秒", "耗时120秒-140秒\n")
    assert not in_file("140", "140 秒", "耗时 120 秒-140 秒\n") and in_file("-140", "140 秒", "耗时 120 秒-140 秒\n")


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


@case
def only_whole_numbers_after_a_reference_word_are_references():
    for msg, raw in (("本轮Step 100%", "100%"), ("当前step 84.7%", "84.7%"), ("当前Step 3.14", "3.14"), ("当前Step 47/50", "47/50"),
                     ("当前Step 1e5", "1e5"), ("本轮#100%", "100%"), ("Step 100%", "100%"), ("at step 84.7 %", "84.7 %"),
                     ("Step 3.14s", "3.14s"), ("step 1,200", "1,200"),
                     ("第84.7%节", "84.7%"), ("如图84.7%", "84.7%"), ("见表3.2ms", "3.2ms"), ("训练3万 84.7%", "84.7%")):
        assert [n[0] for n in R.numbers(msg, strong_only=True)] == [raw], msg
    for msg in ("见Step 120", "在line 120处", "Step 120完成", "Section 3.2 and Figure 12.4.", "见 Table 3.2", "part 1/2",
                "Section 3.2中的说明", "Table 3.2の結果", "详见第3.2节", "第 3.2.1 章", "如图3.2所示", "见表 12.4。"):
        assert R.numbers(msg, strong_only=True) == [], msg


@case
def a_quote_that_cuts_an_exponent_fraction_version_or_name_is_rejected():
    for source, quote, value in (
        ("误差为1e-120元", "20元", "120"), ("误差为1.5e120元", "0元", "120"), ("已通过47/500项", "00项", "500"), ("已通过47 / 500项", "00项", "500"),
        ("版本1.2.345版", "345版", "345"), ("版本1.2.345版", "45版", "345"), ("编号abc120号", "20号", "20"), ("编号x1.500号", "500号", "500"),
        ("error 1e-120 here", "20 here", "120"), ("passed 47/500 tests", "00 tests", "500"), ("release 1.2.345 is out", "45 is", "45"),
        ("误差为1e-120元", "-120元", "-120"), ("误差为3.25e-500元", "e-500元", "500"), ("已通过47 / 500项", "/ 500项", "500"), ("到2026-10-27为止", "到2026-", "2026"),
        ("日期2026-10-27号", "7号", "27"), ("版本2.1.345版", "版本2", "2.1"), ("见a.py:1200行", "200行", "1200"), ("rate 1.5e120abc", "0abc", "1"),
        ("rate 3.25abc", "25abc", "3"), ("rate 1.5e-5abc", "-5abc", "1"), ("done 250 / 1000abc", "/ 1000a", "250"), ("时间14:35分", "5分", "35"),
        ("于2026-10-27 14:35", "7 14:", "3535"), ("2026-10-27 14:35 INFO done", "14:35 INFO", "35"),
        ("価格は1万2500円", "1万2500円", "2500"), ("가격은 3만 5000원", "3만 5000원", "5000"),
    ):
        d = project([{"id": "r1", "value": value, "kind": "file", "path": "log.txt", "quote": quote}], files={"log.txt": ""})
        open(os.path.join(d, "log.txt"), "w", encoding="utf-8").write(source)
        assert "r1" in bad_ids(d), (source, quote, value)
    for source, quote, value in (("误差为1e-120元", "1e-120元", "1e-120"), ("已通过47/500项", "00项", "47/500"), ("利润为1203元", "03元", "1203"),
                                 ("编号abc120号，共47/500项", "20号，共47/5", "47/500"), ("acc84.7%的", "84.7%的", "84.7%"), ("src/a.py:120", "120", "120"),
                                 ("wrote ckpt-1.2.3-0.847.pt", "0.847.pt", "0.847"), ("acme-2.1.0-500 passed", "00 passed", "500"), ("损失1.2万元", "1.2万元", "1.2")):
        assert R.mismatch({"quote": quote, "value": value}, R.parse_value(value), source) == "", (source, quote)


def hook(cmd, payload, env=None):
    p = subprocess.run([sys.executable, SCRIPT, cmd], input=json.dumps(payload), capture_output=True, text=True,
                       encoding="utf-8", env=dict(os.environ, **(env or {})))
    assert p.returncode == 0, p.stderr
    return p.stdout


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
def stop_hook_fails_open_on_garbage():
    p = subprocess.run([sys.executable, SCRIPT, "hook-stop"], input="not json", capture_output=True, text=True)
    assert p.returncode == 0 and p.stdout == ""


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
