#!/usr/bin/env python3
"""
Executable eval for project-graveyard. Builds a synthetic graveyard with known
causes of death, runs the scanner against it, and asserts every classifier.

    python3 agent_skills/evals/project-graveyard/test_graveyard.py

Lives in the repo, not in the installable skill: users install only what
runs at runtime; this is what you run BEFORE installing, from the clone.

No dependencies beyond git and the Python stdlib. Creates everything in a
temp directory; touches nothing else. Commit dates are relative to today so
the fixtures never age out.

What it proves (each caught a real bug during development, or guards one):
  - alive / finished / dead separation (incl. "shipped but stable" != dead)
  - deploy_fear, payments_wall, boilerplate_wall, shiny_object classification
  - the shiny_object kill-chain names the right killer
  - config-touch ratio stays sane (once reported 111%)
  - --redact renames projects but keeps the kill-chain intact
  - --redact keeps skipped repo names, relapse names and remote URLs out of the report
  - --state + --mark-resurrected + relapse detection
  - the silence before a resurrection is not counted as a relapse
  - malformed resurrection dates are handled gracefully without breaking day 14/15
  - a hint inside another word (AuthorCard.tsx, "support to", sign_update) is no evidence
  - LogIn, CheckOut, stripeclient/stripewebhook, Paddle billing/webhook, and emoji/WIP rewrites are caught
  - deploy config in a subfolder counts, while fixture/vendor/node_modules/testdata/example copies do not
  - paths with non-ASCII characters are read like any other
  - a folder tracked by a repo above the scan root is not called unversioned; one that no repo tracks still is
  - GIT_DIR and the other variables that point git at another repository do not change the report
  - --json report structure
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                      "..", "..", "project-graveyard", "scripts", "graveyard.py")
EMAIL = "graveyard-eval@example.com"

checks = []


def check(name, ok, detail=""):
    checks.append(ok)
    print("  %s %s%s" % ("PASS" if ok else "FAIL", name, (" — " + detail) if detail and not ok else ""))


def days_ago(n):
    return (datetime.now() - timedelta(days=n)).strftime("%Y-%m-%dT10:00:00")


def repo(root, name, email=EMAIL):
    d = os.path.join(root, name)
    os.makedirs(d)
    subprocess.run(["git", "init", "-q"], cwd=d, check=True)
    subprocess.run(["git", "config", "user.email", email], cwd=d, check=True)
    subprocess.run(["git", "config", "user.name", "eval"], cwd=d, check=True)
    return d


def commit(d, date, msg, files):
    for f in files:
        p = os.path.join(d, f)
        os.makedirs(os.path.dirname(p), exist_ok=True) if "/" in f else None
        with open(p, "a") as fh:
            fh.write("line\n")
    subprocess.run(["git", "add", "-A"], cwd=d, check=True)
    env = dict(os.environ, GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
    subprocess.run(["git", "commit", "-qm", msg], cwd=d, env=env, check=True)


def run(*args, env=None):
    out = subprocess.run([sys.executable, SCRIPT, *args, "--me", EMAIL],
                         capture_output=True, text=True, env=None if env is None else dict(os.environ, **env))
    return out.stdout + out.stderr


def build_graveyard(root):
    # boilerplate wall, then murdered: config-only commits, dies 120d ago;
    # killer-app is born 3 days later (shiny_object should win precedence)
    d = repo(root, "boiler-death")
    commit(d, days_ago(132), "init", ["package.json", ".gitignore"])
    commit(d, days_ago(130), "eslint", [".eslintrc.json", ".prettierrc"])
    commit(d, days_ago(126), "webpack hell", ["webpack.config.js", "tsconfig.json"])
    commit(d, days_ago(123), "more config", ["jest.config.js", "Dockerfile"])
    commit(d, days_ago(120), "tailwind", ["tailwind.config.js", "postcss.config.js"])

    d = repo(root, "killer-app")
    commit(d, days_ago(117), "init", ["README.md", "src/index.js"])
    commit(d, days_ago(2), "still going", ["src/more.js"])  # alive

    # deploy fear: real code, README, 22 commits, no deploy config, dies 70d ago
    d = repo(root, "almost-shipped")
    commit(d, days_ago(126), "init", ["package.json", "README.md"])
    for i in range(1, 21):
        commit(d, days_ago(125 - i), "feat: core %d" % i, ["src/core%d.js" % i])
    commit(d, days_ago(70), "polish readme", ["README.md", "tests/core.test.js"])

    # payments wall: last commits touch stripe/billing, dies 90d ago
    d = repo(root, "pay-wall")
    commit(d, days_ago(116), "init", ["main.py", "README.md"])
    commit(d, days_ago(110), "core logic", ["app/logic.py"])
    commit(d, days_ago(105), "users", ["app/users.py"])
    commit(d, days_ago(91), "start stripe integration", ["app/stripe_checkout.py"])
    commit(d, days_ago(90), "fight stripe webhooks", ["app/billing.py"])
    subprocess.run(["git", "remote", "add", "origin",
                    "https://example.com/x/pay-wall-private.git"], cwd=d, check=True)

    # finished, not dead: silent 150d but deployed + pushed + documented
    # unversioned: a project folder that never got a git init
    nb = os.path.join(root, "never-born")
    os.makedirs(nb)
    open(os.path.join(nb, "package.json"), "w").write("{}\n")
    open(os.path.join(nb, "app.js"), "w").write("// big plans\n")

    d = repo(root, "shipped-tool")
    commit(d, days_ago(150), "ship it", ["README.md", "vercel.json", "src.js"])
    subprocess.run(["git", "remote", "add", "origin",
                    "https://example.com/x/shipped-tool.git"], cwd=d, check=True)


def build_lookalikes(root):
    """Names that only contain a hint, each next to a project that has the real thing."""
    for name, history in {
        "blog": [("init", ["index.html", "Testimonials.tsx", "latest.json", "SPEC.md", "blog.spec"]),
                 ("Show the author", ["AuthorCard.tsx"]), ("List the posts", ["BlogIndex.tsx"]),
                 ("Sign artifacts", ["sign_update.py", "sign-upload.ts"])],
        "members": [("init", ["index.html"]), ("Test it", ["Member.spec.ts"]), ("Log in", ["OAuthButton.tsx"])],
        "signin-ui": [("init", ["index.html"]), ("Add login page", ["LogIn.tsx"])],
        "pong": [("init", ["main.py"]), ("Move", ["paddle.py", "striped_ball.py", "stripes.css"])],
        "ocr-svc": [("init", ["main.py"]), ("OCR hook", ["PaddleOCR/webhook.py", "paddle_ocr.py"])],
        "shop": [("init", ["main.py", "test1.py"]), ("Pay", ["StripeWebhook.ts"])],
        "checkout-ui": [("init", ["main.py"]), ("Pay", ["CheckOut.tsx"])],
        "stripe-flat": [("init", ["main.py"]), ("Pay", ["stripeclient.ts", "stripewebhook.ts"])],
        "paddle-pay": [("init", ["main.py"]), ("Paddle hooks", ["paddle_webhook.ts", "session.ts"])],
        "paddle-split": [("init", ["main.py"]), ("Paddle client", ["paddle.ts"]),
                         ("Hooks and session", ["webhook.ts", "session.ts"])],
        "paddle-billing": [("init", ["main.py"]), ("Billing", ["billing/paddle.ts"])],
        "csv": [("init", ["main.py"]), ("Add export to CSV", ["a.py"]), ("Add support to read Excel", ["b.py"]),
                ("Change the port to 8080", ["c.py"]), ("Add rewrite rules for nginx", ["d.py"]),
                ("🔧 Change the port to 8080", ["e.py"]), ("WIP: set port to 8080", ["f.py"])],
        "spiral": [("init", ["main.py"]), ("refactor: switch to Polars", ["a.py"]), ("[#7] port to Rust", ["b.py"])],
        "emoji-spiral": [("init", ["main.py"]), ("♻️ switch to Polars", ["a.py"]),
                         ("🚧 WIP port to Rust", ["b.py"])],
        "web-and-api": [("init", ["README.md", "api/main.py"]), ("Deploy", ["web/vercel.json"])],
        "non-ascii": [("init", ["サイト/package.json", "サイト/tsconfig.json"]),
                      ("Deploy", ["サイト/vercel.json", "サイト/app.spec.ts", "README-日本語.md"])],
        "sample-deploys": [("init", ["README.md", "app.py"]),
                           ("Add fixtures", ["fixtures/vercel.json", "vendor/pkg/vercel.json",
                                             "node_modules/pkg/fly.toml", "testdata/render.yaml",
                                             "examples/netlify.toml", " vercel.json"])],
    }.items():
        d = repo(root, name)
        for day, (msg, files) in enumerate(history):
            commit(d, days_ago(200 - day), msg, files)

    d = repo(root, "signed")
    commit(d, days_ago(200), "init", ["package.json"])
    raw = subprocess.run(["git", "cat-file", "commit", "HEAD"], cwd=d, capture_output=True, text=True).stdout
    header, message = raw.split("\n\n", 1)
    header = header.split("\ngpgsig ")[0]  # commit.gpgSign may be on
    made_up = "gpgsig -----BEGIN SSH SIGNATURE-----\n made up\n -----END SSH SIGNATURE-----"
    signed = subprocess.run(["git", "hash-object", "-t", "commit", "-w", "--stdin"], cwd=d, text=True,
                            input="%s\n%s\n\n%s" % (header, made_up, message), capture_output=True).stdout.strip()
    subprocess.run(["git", "update-ref", "HEAD", signed], cwd=d, check=True)
    subprocess.run(["git", "config", "log.showSignature", "true"], cwd=d, check=True)


def main():
    root = tempfile.mkdtemp(prefix="graveyard-eval-")
    foreign_root = tempfile.mkdtemp(prefix="graveyard-foreign-eval-")
    lookalike_root = tempfile.mkdtemp(prefix="graveyard-lookalike-eval-")
    try:
        build_graveyard(root)
        d = repo(foreign_root, "payroll-internal-work", "boss@corp.example")
        commit(d, days_ago(90), "init", ["README.md", "apps/web/index.html"])

        print("classification:")
        out = run(os.path.join(d, "apps"))
        check("scanning below a repo root does not call tracked projects unversioned",
              "No git repos found under:" in out and "no git at all" not in out, out)
        out = run(os.path.join(d, "apps"), env={"GIT_CEILING_DIRECTORIES": d})
        check("GIT_CEILING_DIRECTORIES does not hide the repo above the scan root",
              "No git repos found under:" in out and "no git at all" not in out, out)
        out = run(os.path.join(d, "apps", "web"))
        check("scanning a tracked project folder itself reports nothing unversioned",
              "No git repos found under:" in out and "no git at all" not in out, out)
        out = run(root, "--days", "45")
        check("census separates alive/finished/dead",
              "alive: 1   finished: 1   dead: 3" in out, out.splitlines()[2] if out else "no output")
        check("shipped-tool is finished, not eulogized",
              "shipped-tool" in out and "shipped-tool" not in out.split("THE DEAD")[-1])
        check("almost-shipped died of deploy fear",
              "almost-shipped" in out and "deploy fear" in out)
        check("pay-wall died at the payments wall", "payments wall" in out)
        check("boiler-death: shiny object takes precedence", "shiny object" in out)
        check("kill-chain names the killer", "killed by `killer-app`" in out)
        check("config ratio is sane (<=100%)", "111%" not in out and "1.0%%" not in out)
        check("unversioned folder counted, not autopsied",
              "never-born" in out and "no git" in out)
        plain_out = out

        print("evidence:")
        build_lookalikes(lookalike_root)
        rpt = os.path.join(lookalike_root, "report.json")
        run(lookalike_root, "--json", rpt)
        with open(rpt) as f:
            dead = {r["name"]: r for r in json.load(f)["dead"]}
        causes = {name: [c[0] for c in r["causes"]] for name, r in dead.items()}
        check("AuthorCard.tsx, BlogIndex.tsx and sign_update/sign-upload are not auth code",
              causes["blog"] == ["unknown"], str(causes["blog"]))
        check("OAuthButton.tsx is auth code", causes["members"] == ["auth_wall"], str(causes["members"]))
        check("LogIn.tsx is auth code", causes["signin-ui"] == ["auth_wall"], str(causes["signin-ui"]))
        check("the paddle and stripes of a Pong game are not payment code",
              causes["pong"] == ["unknown"], str(causes["pong"]))
        check("PaddleOCR is not payment code", causes["ocr-svc"] == ["unknown"], str(causes["ocr-svc"]))
        check("StripeWebhook.ts is payment code", causes["shop"] == ["payments_wall"], str(causes["shop"]))
        check("CheckOut.tsx is payment code", causes["checkout-ui"] == ["payments_wall"], str(causes["checkout-ui"]))
        check("stripeclient.ts and stripewebhook.ts are payment code",
              causes["stripe-flat"] == ["payments_wall"], str(causes["stripe-flat"]))
        check("Paddle webhook + session gives payments_wall, not auth_wall",
              causes["paddle-pay"] == ["payments_wall"], str(causes["paddle-pay"]))
        check("split Paddle + webhook + session gives payments_wall, not auth_wall",
              causes["paddle-split"] == ["payments_wall"], str(causes["paddle-split"]))
        check("Paddle billing is payment code",
              causes["paddle-billing"] == ["payments_wall"], str(causes["paddle-billing"]))
        check("'support to' and 'the port to 8080' (incl. emoji/WIP) are not rewrites",
              causes["csv"] == ["unknown"], str(causes["csv"]))
        check("'switch to Polars' and 'port to Rust' are rewrites", causes["spiral"] == ["rewrite_spiral"], str(causes["spiral"]))
        check("emoji/WIP rewrite prefixes are detected",
              causes["emoji-spiral"] == ["rewrite_spiral"], str(causes["emoji-spiral"]))
        tested = sorted(name for name, r in dead.items() if r["has_tests"])
        check("Testimonials.tsx, latest.json and SPEC.md are not tests",
              tested == ["members", "non-ascii", "shop"], str(tested))
        check("a deploy config and a README with a non-ASCII path are found",
              dead["non-ascii"]["has_deploy"] and dead["non-ascii"]["has_readme"])
        check("config files with a non-ASCII path count as config",
              dead["non-ascii"]["config_ratio"] == 0.4, str(dead["non-ascii"]["config_ratio"]))
        check("log.showSignature does not hide a config file",
              dead["signed"]["config_ratio"] == 1.0, str(dead["signed"]["config_ratio"]))
        check("deploy config in a subfolder is found", dead["web-and-api"]["has_deploy"])
        check("fixture/vendor/node_modules/testdata/example deploy configs and ' vercel.json' are ignored",
              not dead["sample-deploys"]["has_deploy"])

        print("redaction:")
        out = run(root, "--days", "45", "--redact")
        check("names are redacted", "project-1" in out and "almost-shipped" not in out)
        check("kill-chain survives redaction", "killed by `project-" in out)
        census = r"alive: \d+\s+finished: \d+\s+dead: \d+"
        check("redaction preserves census and pulse scores",
              re.findall(census, out) == re.findall(census, plain_out)
              and re.findall(r"pulse \d+/100", out) == re.findall(r"pulse \d+/100", plain_out))

        out = run(foreign_root, "--days", "45", "--redact")
        check("redacted foreign skip shows count, not name",
              "skipped as not-yours (by commit email): 1 repo(s)" in out
              and "payroll-internal-work" not in out)
        out = run(foreign_root, "--days", "45")
        check("unredacted foreign skip still names repo",
              "skipped as not-yours (by commit email): payroll-internal-work" in out)

        no_repo_root = os.path.join(foreign_root, "no-repos")
        unversioned_secret = os.path.join(no_repo_root, "unversioned-secret")
        os.makedirs(unversioned_secret)
        open(os.path.join(unversioned_secret, "package.json"), "w").write("{}\n")
        out = run(no_repo_root, "--redact")
        check("redacted no-repo branch counts unversioned folders without names",
              "But 1 project folder(s) with no git at all" in out
              and "unversioned-secret" not in out)
        out = run(no_repo_root)
        check("unredacted no-repo branch still names unversioned folders",
              "But 1 project folder(s) with no git at all: unversioned-secret" in out)

        print("git environment and repos above the scan root:")
        # What a hook, `git rebase --exec` or a git alias leaves in the environment: another repository's location.
        foreign_git = os.path.join(d, ".git")
        elsewhere = {"GIT_DIR": foreign_git, "GIT_WORK_TREE": d, "GIT_COMMON_DIR": foreign_git,
                     "GIT_INDEX_FILE": os.path.join(foreign_git, "index"),
                     "GIT_OBJECT_DIRECTORY": os.path.join(foreign_git, "objects"),
                     "GIT_ALTERNATE_OBJECT_DIRECTORIES": os.path.join(foreign_git, "objects"),
                     "GIT_CEILING_DIRECTORIES": root, "GIT_NAMESPACE": "elsewhere", "GIT_PREFIX": "apps/"}
        out = run(no_repo_root, env={"GIT_DIR": foreign_git})
        check("GIT_DIR of another checkout does not hide an unversioned project",
              "But 1 project folder(s) with no git at all: unversioned-secret" in out, out)
        for name, value in sorted(elsewhere.items()):
            out = run(root, "--days", "45", env={name: value})
            check("%s does not change the report" % name, out == plain_out,
                  "\n".join(l for l in out.splitlines() if l not in plain_out.splitlines())[:300])
        out = run(root, "--days", "45", env=elsewhere)
        check("all of them together do not change the report", out == plain_out, out[:300])
        out = run(foreign_root, "--days", "45", env={"GIT_DIR": foreign_git})
        check("the email of the GIT_DIR checkout does not make a foreign repo yours",
              "skipped as not-yours (by commit email): payroll-internal-work" in out, out)

        # An accidental repo above the scan root (a git-inited home or Desktop) that tracks nothing below it
        accidental = os.path.join(foreign_root, "accidental")
        os.makedirs(os.path.join(accidental, "dev", "never-committed"))
        subprocess.run(["git", "init", "-q"], cwd=accidental, check=True)
        open(os.path.join(accidental, "dev", "never-committed", "package.json"), "w").write("{}\n")
        out = run(os.path.join(accidental, "dev"))
        check("a repo above the scan root that tracks nothing below it hides no unversioned project",
              "But 1 project folder(s) with no git at all: never-committed" in out, out)
        open(os.path.join(accidental, ".gitignore"), "w").write("*\n")  # dotfiles in a home repo: all else ignored
        out = run(os.path.join(accidental, "dev"))
        check("nor does it when it ignores everything",
              "But 1 project folder(s) with no git at all: never-committed" in out, out)
        os.makedirs(os.path.join(accidental, "dev", "tracked-app"))
        open(os.path.join(accidental, "dev", "tracked-app", "index.html"), "w").write("<p>\n")
        subprocess.run(["git", "add", "-f", "dev/tracked-app/index.html"], cwd=accidental, check=True)
        out = run(os.path.join(accidental, "dev"))
        check("once the repo above tracks a file below the scan root, the folders are its story",
              "No git repos found under:" in out and "no git at all" not in out, out)

        print("state and relapse:")
        state = os.path.join(root, "state.json")
        run(root, "--days", "45", "--state", state)
        with open(state) as f:
            s = json.load(f)
        check("state records the scan", len(s["last_scan"]["dead"]) == 3)
        check("state includes finished (necromancer needs it)",
              any(r["name"] == "shipped-tool" for r in s["last_scan"].get("finished", [])))
        out = run("--state", state, "--mark-resurrected", os.path.join(root, "almost-shipped"))
        check("resurrection is recorded", "recorded: almost-shipped" in out)
        out = run(root, "--days", "45", "--state", state)
        check("the silence before a resurrection is no relapse",
              "no commit since" in out and "dying again" not in out, out.split("RELAPSE WATCH")[-1][:200])
        with open(state) as f:
            s = json.load(f)
        s["resurrections"][0]["date"] = (datetime.now() - timedelta(days=14)).strftime("%Y-%m-%d")
        with open(state, "w") as f:
            json.dump(s, f)
        out = run(root, "--days", "45", "--state", state)
        check("day 14 resurrection without commits is not a relapse yet",
              "no commit since" in out and "dying again" not in out, out.split("RELAPSE WATCH")[-1][:200])
        s["resurrections"][0]["date"] = (datetime.now() - timedelta(days=15)).strftime("%Y-%m-%d")
        with open(state, "w") as f:
            json.dump(s, f)
        out = run(root, "--days", "45", "--state", state)
        check("day 15 resurrection without commits triggers relapse",
              "silent for 15 days since" in out and "dying again" in out, out.split("RELAPSE WATCH")[-1][:200])
        s["resurrections"][0]["date"] = "not-a-date"
        with open(state, "w") as f:
            json.dump(s, f)
        malformed_res = subprocess.run([sys.executable, SCRIPT, root, "--days", "45", "--state", state, "--me", EMAIL],
                                       capture_output=True, text=True)
        check("malformed resurrection date does not crash",
              malformed_res.returncode == 0 and "invalid" in malformed_res.stdout and "dying again" not in malformed_res.stdout,
              malformed_res.stderr[:200])
        malformed_redacted = run(root, "--days", "45", "--state", state, "--redact")
        check("malformed resurrection date stays redacted under --redact",
              "invalid" in malformed_redacted and "almost-shipped" not in malformed_redacted)
        s["resurrections"][0]["date"] = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")
        with open(state, "w") as f:
            json.dump(s, f)
        out = run(root, "--days", "45", "--state", state)
        check("relapse is detected and named",
              "RELAPSE WATCH" in out and "almost-shipped" in out and "dying again" in out)
        out = run(root, "--days", "45", "--state", state, "--redact")
        check("redacted relapse uses project label",
              "RELAPSE WATCH" in out
              and re.search(r"- project-\d+: resurrected .* dying again", out) is not None
              and "almost-shipped" not in out)

        with open(state) as f:
            s = json.load(f)
        s["resurrections"].append({"path": os.path.join(root, "acme-secret-client"),
                                   "name": "acme-secret-client", "date": days_ago(30)[:10]})
        with open(state, "w") as f:
            json.dump(s, f)
        out = run(root, "--days", "45", "--state", state, "--redact")
        check("missing redacted resurrection uses neutral label",
              "a resurrected project" in out and "no longer found on disk" in out
              and "acme-secret-client" not in out)

        print("json report:")
        rpt = os.path.join(root, "report.json")
        run(root, "--days", "45", "--json", rpt)
        with open(rpt) as f:
            r = json.load(f)
        check("report has alive/finished/dead keys",
              all(k in r for k in ("alive", "finished", "dead")))
        check("dead entries carry causes and pulse",
              all("causes" in d and "pulse" in d for d in r["dead"]))
        redacted_rpt = os.path.join(root, "redacted-report.json")
        run(root, "--days", "45", "--json", redacted_rpt, "--redact")
        with open(redacted_rpt) as f:
            redacted = json.load(f)
        check("redacted JSON hides remote project identifiers",
              "pay-wall-private" not in json.dumps(redacted)
              and any(d["remote"] == "(redacted)" for d in redacted["dead"]))

        print("scans with no dead repositories:")
        for name in ("boiler-death", "almost-shipped", "pay-wall"):
            commit(os.path.join(root, name), days_ago(1), "resume work", ["resumed.py"])
        out = run(root, "--days", "45", "--json", rpt, "--state", state)
        with open(rpt) as f:
            current = json.load(f)
        with open(state) as f:
            current_state = json.load(f)
        check("revived scan replaces stale dead report entries",
              current["dead"] == [] and len(current["alive"]) == 4)
        check("revived scan updates state and preserves resurrection history",
              current_state["last_scan"]["dead"] == []
              and len(current_state["last_scan"]["alive"]) == 4
              and current_state["resurrections"] == s["resurrections"])
        check("relapse watch reports recovery with no dead repositories",
              "almost-shipped: resurrected" in out and "Holding." in out)

        run(root, "--days", "45", "--json", redacted_rpt, "--redact")
        with open(redacted_rpt) as f:
            current = json.load(f)
        check("empty dead report preserves redaction",
              current["dead"] == [] and len(current["alive"]) == 4
              and "almost-shipped" not in json.dumps(current))

        stable_report = os.path.join(root, "stable-report.json")
        run(os.path.join(root, "shipped-tool"), "--json", stable_report)
        stable = json.load(open(stable_report)) if os.path.exists(stable_report) else {}
        check("finished-only scan creates its requested report",
              stable.get("dead") == [] and len(stable.get("finished", [])) == 1)

        skipped_report = os.path.join(root, "skipped-report.json")
        run(foreign_root, "--json", skipped_report)
        skipped = json.load(open(skipped_report)) if os.path.exists(skipped_report) else {}
        check("scan with only foreign repositories writes an empty census",
              skipped.get("alive") == skipped.get("finished") == skipped.get("dead") == [])

        print()
        if all(checks):
            print("PASS — %d/%d checks" % (len(checks), len(checks)))
            return 0
        print("FAIL — %d/%d checks passed" % (sum(checks), len(checks)))
        return 1
    finally:
        shutil.rmtree(root, ignore_errors=True)
        shutil.rmtree(foreign_root, ignore_errors=True)
        shutil.rmtree(lookalike_root, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
