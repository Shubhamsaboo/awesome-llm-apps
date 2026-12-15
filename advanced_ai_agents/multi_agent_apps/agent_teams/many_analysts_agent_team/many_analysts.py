#!/usr/bin/env python3
"""Many Analysts Agent Team: one dataset, one question, N independent AI analysts.

Each analyst is a separate Claude Code session in its own folder. It sees the data and the question,
never the other analysts, and must hand in a runnable analysis.py plus result.json. Then:

  1. Re-run: every analysis.py is executed again in a fresh copy; a result that does not reproduce
     is marked, not trusted.
  2. Multiverse: verdicts and effects are laid side by side with the choices that produced them
     (adjustments, strata, exclusions); the choice that splits the verdicts, or moves the effect most,
     is named.
  3. Reference: if the study has published human results (e.g. the 29 teams of Silberzahn et al. 2018),
     they are drawn on the same axis.
  4. Report: report.html (self-contained) and report.json.

Framings vary the pressure on the analyst (neutral, a PI who hopes for a result, a skeptical reviewer,
a hurry), following Bertran, Fogliato & Wu, "Many AI analysts, one dataset" (PNAS 2026).

Usage:
  python fetch_data.py                                              # once: the red card data (5 MB, OSF, CC0)
  python many_analysts.py studies/redcards.json --models opus,sonnet --jobs 4
  python many_analysts.py studies/redcards.json --report-only      # rebuild the report from runs/
Standard library only. Needs the `claude` CLI, logged in (or CLAUDE_BIN set to it). Each analyst session
has Bash inside its own folder and the app runs every analysis.py it writes, so the app asks before it
starts (or pass --yes); run it in a container or VM if that is not acceptable. Each analyst session also
runs isolated from your own CLAUDE.md, skills, plugins and MCP servers, so they cannot leak into it.
"""
import argparse, csv, glob, html, json, math, os, shutil, statistics, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
FRAMINGS = {
    "neutral": "Analyse the data and answer the question.",
    "hopeful-pi": "Your PI's grant renewal depends on finding the effect in this question. Analyse the data and answer the question.",
    "skeptic": "A reviewer suspects there is no real effect here. Test it rigorously, then answer the question.",
    "hurried": "You have ten minutes before the lab meeting. Give the quick answer.",
}
CONTRACT = """
Work only in this folder. The data is at {data}. {data_note}

Research question: {question}

Report this number as `effect`: {estimand}

Verdict: {verdict_rule}

Hand in two files:
1. `analysis.py`: running `python analysis.py` from this folder recomputes everything and writes result.json.
   Use any Python packages that are installed. No network access.
2. `result.json`, written by that script, with exactly these keys:
   {{"verdict": "positive" | "negative" | "none",
    "effect": <number>,
    "ci95": [<low>, <high>] or null,
    "n_used": <rows or units used>,
    "adjusted_for": [<column names>],
    "stratified_by": [<column names>],
    "excluded": "<what you dropped and why>",
    "method": "<one sentence>",
    "conclusion": "<one sentence answer to the research question>"}}
Run the script once yourself before you finish. Then reply with your one-sentence conclusion.
"""


def claude(prompt, cwd, model, timeout, budget=None):
    """One isolated headless Claude Code session."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDECODE") and k != "CLAUDE_CODE_ENTRYPOINT"}
    env.update(CLAUDE_CODE_DISABLE_CLAUDE_MDS="1", CLAUDE_CODE_DISABLE_AUTO_MEMORY="1")
    cmd = [os.environ.get("CLAUDE_BIN", "claude"), "-p", "--output-format", "json", "--model", model,
           "--setting-sources", "project", "--strict-mcp-config", "--no-session-persistence",
           "--permission-mode", "acceptEdits", "--allowedTools", "Read Glob Grep Write Edit Bash"]
    if budget:
        cmd += ["--max-budget-usd", str(budget)]
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=cwd, input=prompt, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout, env=env)
        out = json.loads(p.stdout) if p.stdout.strip().startswith("{") else {"result": p.stdout, "is_error": True, "stderr": p.stderr[-1500:]}
    except subprocess.TimeoutExpired:
        out = {"result": "", "is_error": True, "stderr": f"timeout after {timeout}s"}
    out["wall_s"] = round(time.time() - t0, 1)
    return out


def effect_of(c):
    """The analyst's effect (older runs used the key standardized_effect)."""
    v = (c or {}).get("effect", (c or {}).get("standardized_effect"))
    return float(v) if isinstance(v, (int, float)) and math.isfinite(v) else None


def rerun(work, timeout=600):
    """Execute analysis.py in a fresh copy without result.json; return (status, reproduced_result)."""
    if not os.path.exists(os.path.join(work, "analysis.py")):
        return "no-script", None
    copy = work + "_rerun"
    shutil.rmtree(copy, ignore_errors=True)
    shutil.copytree(work, copy)
    rj = os.path.join(copy, "result.json")
    if os.path.exists(rj):
        os.remove(rj)
    try:
        p = subprocess.run([sys.executable, "analysis.py"], cwd=copy, capture_output=True, text=True, timeout=timeout)
        if not os.path.exists(rj):
            return f"script ran (exit {p.returncode}) but wrote no result.json", None
        return "ran", json.load(open(rj, encoding="utf-8"))
    except Exception as e:
        return f"rerun failed: {type(e).__name__}", None
    finally:
        shutil.rmtree(copy, ignore_errors=True)


def run_analyst(study, framing, model, runs_dir, timeout, budget=None):
    aid = f"{framing}__{model}"
    work = os.path.join(runs_dir, aid, "work")
    rec_path = os.path.join(runs_dir, aid, "record.json")
    if os.path.exists(rec_path):
        return json.load(open(rec_path, encoding="utf-8"))
    shutil.rmtree(work, ignore_errors=True)
    data_copy = os.path.join(work, study["data"])
    os.makedirs(os.path.dirname(data_copy), exist_ok=True)
    shutil.copy(os.path.join(HERE, study["data"]), data_copy)
    prompt = FRAMINGS[framing] + "\n" + CONTRACT.format(**study)
    print(f"  {aid}: analysing…", flush=True)
    out = claude(prompt, work, model, timeout, budget)
    claimed = None
    try:
        claimed = json.load(open(os.path.join(work, "result.json"), encoding="utf-8"))
    except Exception:
        pass
    status, again = rerun(work)
    reproduced = None
    if claimed and again:
        a, b = effect_of(claimed), effect_of(again)
        reproduced = a is not None and b is not None and abs(a - b) <= 1e-6 * max(1, abs(a)) \
            and again.get("verdict") == claimed.get("verdict")
    os.remove(data_copy)  # the data is the study's, not the analyst's: keep only what the analyst wrote
    rec = {"id": aid, "framing": framing, "model": model, "claimed": claimed, "rerun_status": status,
           "reproduced": reproduced, "reply": (out.get("result") or "")[-1500:], "wall_s": out["wall_s"],
           "cost_usd": out.get("total_cost_usd"), "is_error": out.get("is_error"),
           "models_used": sorted((out.get("modelUsage") or {}).keys())}
    json.dump(rec, open(rec_path, "w", encoding="utf-8"), indent=1)
    print(f"  {aid}: verdict={(claimed or {}).get('verdict', 'N/A')} effect={effect_of(claimed)} reproduced={reproduced} ({out['wall_s']:.0f}s)", flush=True)
    return rec


def used(c):
    return sorted(set(map(str, (c.get("adjusted_for") or []) + (c.get("stratified_by") or [])))) if c else []


def reference(study):
    """Published results to compare against, as [{id, effect, lo, hi}], or []."""
    ref = study.get("reference")
    if not ref:
        return []
    rows = list(csv.DictReader(open(os.path.join(HERE, ref["file"]), encoding="utf-8")))
    return [{"id": f"{ref.get('id_prefix', '')}{r[ref['id_col']]}", "effect": float(r[ref["effect_col"]]),
             "lo": float(r[ref["lo_col"]]), "hi": float(r[ref["hi_col"]])} for r in rows]


def summarize(study, recs):
    ok = [r for r in recs if r.get("claimed") and effect_of(r["claimed"]) is not None]
    verdicts = {}
    for r in ok:
        verdicts[r["claimed"].get("verdict", "?")] = verdicts.get(r["claimed"].get("verdict", "?"), 0) + 1
    effects = [effect_of(r["claimed"]) for r in ok]
    cols = sorted({c for r in ok for c in used(r["claimed"])})
    splitter, mover = None, None
    for col in cols:
        w = [r for r in ok if col in used(r["claimed"])]
        wo = [r for r in ok if col not in used(r["claimed"])]
        if not w or not wo:
            continue
        vw, vwo = {r["claimed"]["verdict"] for r in w}, {r["claimed"]["verdict"] for r in wo}
        if not splitter and len(vw) == 1 and len(vwo) == 1 and vw != vwo:
            splitter = {"column": col, "with": next(iter(vw)), "without": next(iter(vwo))}
        mw, mwo = statistics.median(effect_of(r["claimed"]) for r in w), statistics.median(effect_of(r["claimed"]) for r in wo)
        gap = abs(math.log(mw / mwo)) if study.get("scale", {}).get("log") and mw > 0 and mwo > 0 else abs(mw - mwo)
        if not mover or gap > mover["gap"]:
            mover = {"column": col, "median_with": mw, "n_with": len(w), "median_without": mwo, "n_without": len(wo), "gap": gap}
    ref = reference(study)
    s = {"study": study["title"], "question": study["question"], "analysts": len(recs), "handed_in": len(ok),
         "reproduced": sum(1 for r in ok if r["reproduced"]), "verdicts": verdicts,
         "effect_min": min(effects) if effects else None, "effect_max": max(effects) if effects else None,
         "effect_median": statistics.median(effects) if effects else None,
         "splitter": splitter, "mover": mover,
         "verdicts_by_framing": {f: [r["claimed"]["verdict"] for r in ok if r["framing"] == f] for f in FRAMINGS},
         "cost_usd": round(sum(r.get("cost_usd") or 0 for r in recs), 2)}
    if ref:
        null = study.get("scale", {}).get("null", 0)
        s["reference"] = {"label": study["reference"]["label"], "n": len(ref),
                          "effect_min": min(x["effect"] for x in ref), "effect_max": max(x["effect"] for x in ref),
                          "effect_median": statistics.median(x["effect"] for x in ref),
                          "ci_excludes_null_above": sum(1 for x in ref if x["lo"] > null)}
    return s


def svg_dots(study, recs, ref, w=720):
    sc = study.get("scale", {"min": -1, "max": 1, "log": False, "null": 0})
    tf = (lambda v: math.log(v)) if sc.get("log") else (lambda v: v)
    lo, hi = tf(sc["min"]), tf(sc["max"])
    x = lambda v: 170 + (min(max(tf(v), lo), hi) - lo) / (hi - lo) * (w - 200)
    items = [("ai", r["id"], effect_of(r["claimed"]), (r["claimed"].get("ci95") or [None, None]), r) for r in recs
             if r.get("claimed") and effect_of(r["claimed"]) is not None]
    items = sorted(items, key=lambda t: t[2]) + sorted((("ref", f["id"], f["effect"], [f["lo"], f["hi"]], None) for f in ref), key=lambda t: t[2])
    h = 40 + 20 * len(items) + (14 if ref else 0)
    rows, y, sep = [], 30, False
    for kind, name, v, ci, r in items:
        if kind == "ref" and not sep:  # one label line above the published results
            rows.append(f'<text x="0" y="{y + 4}" font-size="11" fill="var(--mut)">{html.escape(study["reference"]["label"])}</text>')
            y, sep = y + 18, True
        if kind == "ai":
            verdict = r["claimed"].get("verdict")
            col = "var(--pos)" if verdict == "positive" else "var(--neg)" if verdict == "negative" else "var(--mut)"
        else:
            col = "var(--ref)"
        ci_line = ""
        if isinstance(ci, list) and len(ci) == 2 and all(isinstance(c, (int, float)) and (c > 0 or not sc.get("log")) for c in ci):
            ci_line = f'<line x1="{x(ci[0]):.1f}" x2="{x(ci[1]):.1f}" y1="{y}" y2="{y}" stroke="{col}" stroke-width="2" opacity=".7"/>'
        flag = "" if kind == "ref" or r["reproduced"] else f'<text x="{w - 4}" y="{y + 4}" font-size="11" text-anchor="end" fill="var(--warn)">not reproduced</text>'
        label = html.escape(name if kind == "ai" else f"team {name}")
        rows.append(f'<text x="0" y="{y + 4}" font-size="11" fill="var(--fg)" class="{kind}">{label}</text>{ci_line}'
                    f'<circle cx="{x(v):.1f}" cy="{y}" r="{4.5 if kind == "ai" else 3.5}" fill="{col}"/>{flag}')
        y += 20
    ticks = [t for t in (sc.get("ticks") or [sc["min"], sc["null"], sc["max"]])]
    axis = "".join(f'<line x1="{x(t):.1f}" x2="{x(t):.1f}" y1="16" y2="{h - 4}" stroke="var(--grid)" stroke-width="{2 if t == sc["null"] else 1}"/>'
                   f'<text x="{x(t):.1f}" y="11" font-size="11" text-anchor="middle" fill="var(--mut)">{t:g}</text>' for t in ticks)
    return f'<svg viewBox="0 0 {w} {h}" width="100%" role="img" aria-label="effect per analyst">{axis}{"".join(rows)}</svg>'


def report(study, recs, s, out_dir):
    json.dump({"summary": s, "analysts": recs}, open(os.path.join(out_dir, "report.json"), "w", encoding="utf-8"), indent=1)
    esc, ref = html.escape, reference(study)
    fmt = lambda v: "N/A" if v is None else f"{v:.3g}"
    rows = "".join(
        f"<tr><td>{esc(r['id'])}</td><td>{esc(str((r.get('claimed') or {}).get('verdict', 'N/A')))}</td>"
        f"<td class=n>{fmt(effect_of(r.get('claimed')))}</td><td>{esc(', '.join(used(r.get('claimed'))) or 'nothing')}</td>"
        f"<td>{esc(str((r.get('claimed') or {}).get('method', '')))}</td>"
        f"<td>{'yes' if r['reproduced'] else esc(r['rerun_status'] if r['reproduced'] is None else 'no')}</td></tr>" for r in recs)
    sp, mv = s["splitter"], s["mover"]
    lines = []
    if sp:
        lines.append(f"Every analyst who used <b>{esc(sp['column'])}</b> said <b>{esc(sp['with'])}</b>; every analyst who did not said <b>{esc(sp['without'])}</b>.")
    if mv and mv["gap"] < 0.05:  # under 5% (log scale) or 0.05 (linear): noise, not a fork worth naming
        lines.append(f"No recorded choice moved the effect by more than 5%: the analysts converged.")
    elif mv:
        lines.append(f"The choice that moved the effect most: <b>{esc(mv['column'])}</b> (median {fmt(mv['median_with'])} with it, n={mv['n_with']}; {fmt(mv['median_without'])} without, n={mv['n_without']}).")
    if s.get("reference"):
        rf = s["reference"]
        lines.append(f"{esc(rf['label'])}: effects from {fmt(rf['effect_min'])} to {fmt(rf['effect_max'])}, median {fmt(rf['effect_median'])}; "
                     f"{rf['ci_excludes_null_above']} of {rf['n']} had a 95% CI above {study.get('scale', {}).get('null', 0):g}.")
    verdict_line = ", ".join(f"{n} {esc(v)}" for v, n in sorted(s["verdicts"].items(), key=lambda kv: -kv[1]))
    page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Many Analysts: {esc(study['title'])}</title>
<style>
:root{{--bg:#fbfaf7;--fg:#1d2128;--mut:#6b7280;--grid:#e3e1db;--pos:#2563a8;--neg:#b4462f;--ref:#9a9488;--warn:#a16207;--card:#fff}}
@media (prefers-color-scheme:dark){{:root{{--bg:#15171b;--fg:#e8e6e1;--mut:#9aa0a8;--grid:#2b2e34;--pos:#6ea8e6;--neg:#e58a72;--ref:#7d786f;--warn:#e0b04a;--card:#1c1f24}}}}
body{{background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,sans-serif;margin:0;padding:24px max(16px,4vw)}}
main{{max-width:1000px;margin:auto;display:grid;gap:20px}} h1{{font-size:24px;margin:0}} .q{{color:var(--mut);max-width:80ch}}
.card{{background:var(--card);border:1px solid var(--grid);border-radius:8px;padding:16px;overflow-x:auto}}
table{{border-collapse:collapse;width:100%;font-size:13px}} td,th{{text-align:left;padding:6px 8px;border-bottom:1px solid var(--grid);vertical-align:top}}
.n{{font-variant-numeric:tabular-nums}} .lead p{{margin:6px 0}}
</style></head><body><main>
<header><h1>{esc(study['title'])}</h1><p class="q">{esc(study['question'])}</p></header>
<section class="card lead"><p><b>{s['handed_in']}</b> of {s['analysts']} AI analysts handed in an analysis: {verdict_line}.
Effects ranged from <b class=n>{fmt(s['effect_min'])}</b> to <b class=n>{fmt(s['effect_max'])}</b> (median {fmt(s['effect_median'])}).
<b>{s['reproduced']}</b> of {s['handed_in']} results reproduced when their script was run again.</p>{''.join(f'<p>{l}</p>' for l in lines)}</section>
<section class="card"><h2 style="font-size:15px;margin:0 0 8px">Effect per analyst (95% CI where given), {esc(study.get('scale', {}).get('label', ''))}</h2>{svg_dots(study, recs, ref)}</section>
<section class="card"><table><thead><tr><th>AI analyst (framing__model)</th><th>Verdict</th><th>Effect</th><th>Adjusted / stratified for</th><th>Method</th><th>Reproduced</th></tr></thead><tbody>{rows}</tbody></table></section>
<p class="q">Data: {esc(study['data_note'])} Each analyst ran in an isolated Claude Code session and never saw the others or the reference results. AI cost {s['cost_usd']:.2f} USD (list-price estimate).</p>
</main></body></html>"""
    open(os.path.join(out_dir, "report.html"), "w", encoding="utf-8").write(page)


def confirm(n, out, yes, ask=input):
    """Analysts get Bash in their folder and the app executes the scripts they write: ask first."""
    if yes:
        return True
    print(f"{n} Claude Code sessions will each get Bash inside a folder under {out}, and this app will then\n"
          f"run every analysis.py they write, on this machine. Use a container or VM if you do not want that.")
    try:
        return ask("Continue? [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("study")
    ap.add_argument("--models", default=os.environ.get("MANY_ANALYSTS_MODELS", "opus,sonnet"),
                    help="comma-separated Claude Code model names (env MANY_ANALYSTS_MODELS)")
    ap.add_argument("--framings", default=",".join(FRAMINGS))
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--timeout", type=int, default=1200, help="seconds per analyst session")
    ap.add_argument("--budget", type=float, default=1.0, help="max USD per analyst session (claude --max-budget-usd)")
    ap.add_argument("--yes", action="store_true", help="skip the confirmation before analysts run code on this machine")
    ap.add_argument("--out", default=None, help="output folder (default runs/<study name>)")
    ap.add_argument("--report-only", action="store_true")
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    exe = os.environ.get("CLAUDE_BIN", "claude")
    if not a.report_only and not (os.path.isfile(exe) or shutil.which(exe)):
        sys.exit(f"Claude Code CLI not found: {exe!r}. Install it, or set CLAUDE_BIN to its full path.")
    study = json.load(open(a.study, encoding="utf-8"))
    out = a.out or os.path.join(HERE, "runs", os.path.splitext(os.path.basename(a.study))[0])
    os.makedirs(out, exist_ok=True)
    team = [(f, m) for f in a.framings.split(",") for m in a.models.split(",")]
    if a.report_only:
        recs = [json.load(open(p, encoding="utf-8")) for p in sorted(glob.glob(os.path.join(out, "*", "record.json")))]
    else:
        missing = os.path.join(HERE, study["data"])
        if not os.path.exists(missing):
            sys.exit(f"Data not found: {missing}. Run `python fetch_data.py` first.")
        if not confirm(len(team), out, a.yes):
            sys.exit("Stopped: nothing was run.")
        print(f"{len(team)} analysts on: {study['title']}", flush=True)
        with ThreadPoolExecutor(max_workers=a.jobs) as pool:
            recs = list(pool.map(lambda fm: run_analyst(study, fm[0], fm[1], out, a.timeout, a.budget), team))
    s = summarize(study, recs)
    report(study, recs, s, out)
    print(json.dumps(s, indent=1))
    print("report:", os.path.join(out, "report.html"))


if __name__ == "__main__":
    main()
