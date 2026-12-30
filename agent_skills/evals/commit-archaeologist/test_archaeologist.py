#!/usr/bin/env python3
"""Deterministic eval for the commit-archaeologist skill.

Builds a temporary git repository with a known file history, runs the skill's
offline script, and checks the resulting dig report.

    python3 agent_skills/evals/commit-archaeologist/test_archaeologist.py

Python stdlib plus git only. The fixture never touches the source checkout.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile


SCRIPT = os.path.abspath(os.path.join(
    os.path.dirname(__file__),
    "..", "..", "commit-archaeologist", "scripts", "archaeologist.py",
))
EMAIL = "archaeologist-eval@example.com"
checks = []


def check(name, condition, detail=""):
    checks.append(bool(condition))
    status = "PASS" if condition else "FAIL"
    suffix = " - %s" % detail if detail and not condition else ""
    print("  %s %s%s" % (status, name, suffix))


def git(repo, *args, env=None):
    result = subprocess.run(
        ["git", *args], cwd=repo, env=env, capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "git command failed")
    return result.stdout.strip()


def write(repo, path, content):
    target = os.path.join(repo, path)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "w", encoding="utf-8") as handle:
        handle.write(content)


def commit(repo, date, message, files):
    for path, content in files.items():
        write(repo, path, content)
    git(repo, "add", "-A")
    env = dict(
        os.environ,
        GIT_AUTHOR_DATE=date,
        GIT_COMMITTER_DATE=date,
    )
    git(repo, "commit", "-m", message, env=env)
    return git(repo, "rev-parse", "HEAD")


def build_repo(root):
    repo = os.path.join(root, "fixture")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "Ada Archaeologist")
    git(repo, "config", "user.email", EMAIL)

    introduced = commit(
        repo,
        "2026-01-01T10:00:00+0000",
        "feat: introduce calculator #12",
        {
            "src/calculator.py": (
                "def add(values):\n"
                "    return sum(values)\n"
            ),
            "docs/decision.md": "Calculator experiment notes.\n",
        },
    )
    refactored = commit(
        repo,
        "2026-01-02T10:00:00+0000",
        "refactor: name the accumulator",
        {
            "src/calculator.py": (
                "def add(values):\n"
                "    total = 0\n"
                "    for value in values:\n"
                "        total += value\n"
                "    return total\n"
            ),
            "src/helpers.py": (
                "def normalize_zero():\n"
                "    return 0\n"
            ),
        },
    )
    workaround = commit(
        repo,
        "2026-01-03T10:00:00+0000",
        "fix: temporary workaround for empty totals #34",
        {
            "src/calculator.py": (
                "from .helpers import normalize_zero\n\n"
                "def add(values):\n"
                "    total = 0\n"
                "    for value in values:\n"
                "        total += value\n"
                "    return total if values else normalize_zero()\n"
            ),
            "src/helpers.py": (
                "def normalize_zero():\n"
                "    # Keep the legacy integer return type.\n"
                "    return 0\n"
            ),
        },
    )
    return repo, [introduced, refactored, workaround]


def run(repo, *args, file_path="src/calculator.py"):
    return subprocess.run(
        [sys.executable, SCRIPT, repo, file_path, *args],
        capture_output=True,
        text=True,
    )


def check_quoted_paths(root, label, old_path, new_path, companion):
    repo = os.path.join(root, label)
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "Ada Archaeologist")
    git(repo, "config", "user.email", EMAIL)
    git(repo, "config", "core.quotePath", "true")
    commit(repo, "2026-01-01T10:00:00+0000", "feat: add module", {
        old_path: "value = 1\n", companion: "First notes.\n",
    })
    commit(repo, "2026-01-02T10:00:00+0000", "fix: update module", {
        old_path: "value = 2\n", companion: "Updated notes.\n",
    })
    git(repo, "mv", old_path, new_path)
    git(repo, "commit", "-m", "refactor: rename module")

    result = run(repo, "--json", file_path=new_path)
    check(label + ": report exits cleanly", result.returncode == 0, result.stderr)
    if result.returncode != 0:
        return
    report = json.loads(result.stdout)
    check(
        label + ": changed files preserve literal names",
        set(report["introduced_by"]["changed_files"]) == {old_path, companion},
        str(report["introduced_by"]["changed_files"]),
    )
    check(
        label + ": rename preserves both paths",
        report["timeline"][-1]["renames"] == [{"from": old_path, "to": new_path}],
        str(report["timeline"][-1]["renames"]),
    )
    check(
        label + ": historical aliases include the original name",
        set(report["region"]["historical_paths"]) == {old_path, new_path},
        str(report["region"]["historical_paths"]),
    )
    check(
        label + ": only the companion is a repeated co-change",
        [(item["file"], item["count"]) for item in report["co_changed"]]
        == [(companion, 2)],
        str(report["co_changed"]),
    )


def new_repo(root, label):
    repo = os.path.join(root, label)
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "Ada Archaeologist")
    git(repo, "config", "user.email", EMAIL)
    return repo


def check_line_range_after_rename(root):
    repo = new_repo(root, "renamed-lines")
    for day in (1, 2, 3):
        commit(repo, "2026-01-0%dT10:00:00+0000" % day, "fix: set value %d" % day, {
            "old.py": "value = %d\n" % day, "notes.md": "Value %d.\n" % day,
        })
    git(repo, "mv", "old.py", "new.py")
    git(repo, "commit", "-m", "refactor: rename module")
    result = run(repo, "--lines", "1-1", "--json", file_path="new.py")
    report = json.loads(result.stdout) if result.returncode == 0 else {}
    check("a line range knows the file's old name",
          report.get("region", {}).get("historical_paths") == ["new.py", "old.py"],
          result.stderr or str(report.get("region")))
    check("a line range does not report the old name as a companion",
          [(item["file"], item["count"]) for item in report.get("co_changed", [])]
          == [("notes.md", 3)], str(report.get("co_changed")))


def check_shallow_clone(root):
    full = new_repo(root, "full")
    commit(full, "2026-01-01T10:00:00+0000", "feat: add module", {"module.py": "a = 1\n"})
    commit(full, "2026-01-02T10:00:00+0000", "docs: explain setup workaround #77", {"setup.md": "Setup.\n"})
    commit(full, "2026-01-03T10:00:00+0000", "fix: module and setup", {
        "module.py": "a = 1\nb = 2\n", "setup.md": "Setup, step two.\n",
    })
    shallow = os.path.join(root, "shallow")
    git(root, "clone", "-q", "--depth", "2", "file://" + full.replace(os.sep, "/"), shallow)
    result = run(shallow, "--json", file_path="module.py")
    report = json.loads(result.stdout) if result.returncode == 0 else {}
    human = run(shallow, file_path="module.py").stdout
    check("shallow clone: the report says that older commits are missing",
          report.get("region", {}).get("shallow") is True
          and "shallow clone boundary" in human
          and "Oldest visible commit" in human
          and "Introduced by" not in human
          and "git fetch --unshallow" in human,
          result.stderr or human)
    check("shallow clone: the last commit it has is no evidence",
          report.get("co_changed") == []
          and report.get("intent_signals") == []
          and report.get("introduced_by", {}).get("intent_signals") == []
          and report.get("timeline", [{}])[0].get("intent_signals") == [],
          str((report.get("co_changed"), report.get("intent_signals"),
               report.get("introduced_by", {}).get("intent_signals"))))
    whole = json.loads(run(full, "--json", file_path="module.py").stdout)
    check("full clone: the report is not marked as shallow", whole["region"].get("shallow") is False)

    # Depth 1 (zero non-boundary commits) must not divide by zero.
    depth1 = os.path.join(root, "shallow-depth1")
    git(root, "clone", "-q", "--depth", "1", "file://" + full.replace(os.sep, "/"), depth1)
    d1_res = run(depth1, "--json", file_path="module.py")
    d1 = json.loads(d1_res.stdout) if d1_res.returncode == 0 else {}
    check("depth-1 shallow clone guards zero eligible commits",
          d1_res.returncode == 0
          and d1.get("region", {}).get("shallow") is True
          and d1.get("region", {}).get("co_change_threshold") == 2
          and d1.get("co_changed") == []
          and d1.get("introduced_by", {}).get("intent_signals") == [],
          d1_res.stderr or str(d1))

    # Boundary entry excluded from both co-change threshold and ratio:
    # 1 boundary commit + 6 non-boundary commits = 7 timeline entries.
    # Including the boundary would raise threshold to (7+2)//3 = 3 and deflate 2/7 = 0.286;
    # excluding it keeps threshold at (6+2)//3 = 2 and ratio at 2/6 = 0.333.
    full7 = new_repo(root, "full7")
    commit(full7, "2026-01-01T10:00:00+0000", "feat: seed module", {"module.py": "v = 0\n"})
    commit(full7, "2026-01-02T10:00:00+0000", "docs: boundary #88", {"boundary.md": "b\n"})
    for day in range(3, 9):
        files = {"module.py": "v = %d\n" % day}
        if day in (3, 4):
            files["helper.py"] = "h = %d\n" % day
        if day == 8:
            files["recent.py"] = "r = 1\n"
        commit(full7, "2026-01-0%dT10:00:00+0000" % day, "fix: step %d" % day, files)
    shallow7 = os.path.join(root, "shallow7")
    git(root, "clone", "-q", "--depth", "7", "file://" + full7.replace(os.sep, "/"), shallow7)
    s7 = json.loads(run(shallow7, "--json", file_path="module.py").stdout)
    check("shallow boundary excluded from co-change threshold and ratio",
          len(s7["timeline"]) == 7
          and s7["region"]["co_change_threshold"] == 2
          and s7["co_changed"] == [{
              "file": "helper.py",
              "count": 2,
              "commit_ratio": round(2 / 6, 3),
              "commits": [s7["timeline"][1]["hash"], s7["timeline"][2]["hash"]],
          }]
          and s7["introduced_by"]["intent_signals"] == []
          and s7["timeline"][0]["intent_signals"] == [],
          str((s7["region"], s7["co_changed"], s7["introduced_by"]["intent_signals"])))
    recent = json.loads(run(shallow7, "--json", file_path="recent.py").stdout)
    check("file created after shallow boundary is not marked shallow",
          recent["region"]["shallow"] is False, str(recent["region"]))


def check_one_author_under_two_names(root):
    repo = new_repo(root, "mailmap")
    git(repo, "config", "user.name", "ada-old")
    git(repo, "config", "user.email", "old@example.com")
    commit(repo, "2026-01-01T10:00:00+0000", "feat: add module", {"module.py": "a = 1\n"})
    git(repo, "config", "user.name", "Ada Archaeologist")
    git(repo, "config", "user.email", EMAIL)
    commit(repo, "2026-01-02T10:00:00+0000", "fix: update module", {
        "module.py": "a = 1\nb = 2\n",
        ".mailmap": "Ada Archaeologist <%s> <old@example.com>\n" % EMAIL,
    })
    report = json.loads(run(repo, "--json", file_path="module.py").stdout)
    check("an author with a .mailmap entry is listed once",
          report["authors"] == [{"name": "Ada Archaeologist", "email": EMAIL,
                                 "current_lines": 2, "timeline_commits": 2}],
          str(report["authors"]))


def check_signed_commit(root):
    repo = new_repo(root, "signed")
    commit(repo, "2026-01-01T10:00:00+0000", "style: use #3b82f6 for links, #41を修正", {
        "module.py": "a = 1\n",
    })
    header, message = git(repo, "cat-file", "commit", "HEAD").split("\n\n", 1)
    made_up = "gpgsig -----BEGIN SSH SIGNATURE-----\n made up\n -----END SSH SIGNATURE-----"
    signed = subprocess.run(
        ["git", "hash-object", "-t", "commit", "-w", "--stdin"], cwd=repo,
        input="%s\n%s\n\n%s\n" % (header, made_up, message), capture_output=True, text=True,
    ).stdout.strip()
    git(repo, "update-ref", "HEAD", signed)
    git(repo, "config", "log.showSignature", "true")
    result = run(repo, "--json", file_path="module.py")
    report = json.loads(result.stdout) if result.returncode == 0 else {}
    check("log.showSignature does not break the report",
          [entry["hash"] for entry in report.get("timeline", [])] == [signed], result.stderr)
    check("a color is rejected while non-ASCII issue suffix #41を修正 is kept",
          [signal["evidence"] for signal in report.get("intent_signals", [])] == ["#41"],
          str(report.get("intent_signals")))


def check_path_through_link(root):
    repo = new_repo(root, "linked")
    commit(repo, "2026-01-01T10:00:00+0000", "feat: add module", {"src/module.py": "a = 1\n"})
    link = os.path.join(root, "link")
    os.symlink(repo, link)
    result = run(link, "--json", file_path=os.path.join(link, "src", "module.py"))
    check("an absolute path below a symbolic link is inside the repository",
          result.returncode == 0
          and json.loads(result.stdout)["region"]["file"] == "src/module.py", result.stderr)


def check_head_file(root):
    repo = new_repo(root, "head-file")
    path = "src/cache.py"
    introduced = commit(repo, "2026-01-01T10:00:00+0000", "add cache", {
        path: "size = 1\n",
        "src/other.py": "age = 2\n",
    })
    directory = run(repo, "--json", file_path="src")
    check("a directory is not a file even when it contains tracked files",
          directory.returncode == 2 and "not tracked" in directory.stderr, directory.stderr)

    git(repo, "rm", "--", path)
    result = run(repo, "--lines", "1-1", "--json", file_path=path)
    report = json.loads(result.stdout) if result.returncode == 0 else {}
    check("staging a deletion does not hide a file still present at HEAD",
          report.get("introduced_by", {}).get("hash") == introduced, result.stderr)

    commit(repo, "2026-01-02T10:00:00+0000", "remove cache", {})
    write(repo, path, "enabled = True\n")
    git(repo, "add", "--", path)
    staged = run(repo, "--json", file_path=path)
    check("a staged addition does not inherit the deleted file's history",
          staged.returncode == 2 and "not tracked" in staged.stderr, staged.stderr)


def check_literal_pathspecs(root):
    repo = os.path.join(root, "literal-pathspecs")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "Ada Archaeologist")
    git(repo, "config", "user.email", EMAIL)
    introduced = commit(repo, "2026-01-01T10:00:00+0000", "feat: add draft", {
        "src/[draft].py": "value = 1\n",
    })
    commit(repo, "2026-01-02T10:00:00+0000", "feat: unrelated module", {
        "src/d.py": "other = 2\n",
    })
    updated = commit(repo, "2026-01-03T10:00:00+0000", "fix: update draft", {
        "src/[draft].py": "value = 3\n",
    })
    result = run(repo, "--json", file_path="src/[draft].py")
    report = json.loads(result.stdout) if result.returncode == 0 else {}
    check("literal bracket filename excludes glob-matched commits",
          result.returncode == 0
          and [item["hash"] for item in report.get("timeline", [])] == [introduced, updated],
          result.stderr or str(report.get("timeline")))
    missing = run(repo, "--json", file_path="src/[d].py")
    check("a pattern matching another tracked file is not a tracked filename",
          missing.returncode != 0 and "not tracked" in missing.stderr,
          missing.stderr)


def check_merge_resolution(root):
    repo = os.path.join(root, "merge-resolution")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "Ada Archaeologist")
    git(repo, "config", "user.email", EMAIL)
    commit(repo, "2026-01-01T10:00:00+0000", "feat: add target", {
        "target.txt": "original\n", "companion.txt": "original notes\n",
    })
    main_branch = git(repo, "branch", "--show-current")
    git(repo, "checkout", "-qb", "topic")
    topic = commit(repo, "2026-01-02T10:00:00+0000", "fix: topic approach", {
        "target.txt": "topic\n",
        "topic-only.txt": "inherited from the topic branch\n",
    })
    git(repo, "checkout", "-q", main_branch)
    main_change = commit(repo, "2026-01-03T10:00:00+0000", "fix: main approach", {
        "target.txt": "main\n",
    })
    merge = subprocess.run(
        ["git", "merge", "--no-ff", "topic", "-m", "Merge topic"],
        cwd=repo, capture_output=True, text=True,
    )
    if merge.returncode != 1 or not git(repo, "ls-files", "-u"):
        raise RuntimeError("fixture must produce a real merge conflict")
    resolved = commit(repo, "2026-01-04T10:00:00+0000", "Merge topic: workaround #99", {
        "target.txt": "resolved\n", "companion.txt": "resolution notes\n",
    })

    for mode, args in [("file", []), ("lines", ["--lines", "1-1"])]:
        result = run(repo, *args, "--json", file_path="target.txt")
        check(mode + ": merge report exits cleanly", result.returncode == 0, result.stderr)
        if result.returncode != 0:
            continue
        report = json.loads(result.stdout)
        hashes = [entry["hash"] for entry in report["timeline"]]
        check(mode + ": conflict resolution is retained exactly once", hashes.count(resolved) == 1)
        check(mode + ": both parent histories remain visible", {topic, main_change}.issubset(hashes))
        entry = next((entry for entry in report["timeline"] if entry["hash"] == resolved), {})
        check(mode + ": resolution records actual changed files",
              set(entry.get("changed_files", [])) == {"target.txt", "companion.txt"})
        check(mode + ": merge intent reaches the report",
              any(signal["commit"] == resolved and signal["evidence"] == "#99"
                  for signal in report["intent_signals"]))
        check(mode + ": resolution companion reaches co-change evidence",
              [(item["file"], item["count"]) for item in report["co_changed"]]
              == [("companion.txt", 2)])

    git(repo, "mv", "target.txt", "renamed.txt")
    git(repo, "commit", "-m", "refactor: rename resolved file")
    renamed = run(repo, "--json", file_path="renamed.txt")
    report = json.loads(renamed.stdout) if renamed.returncode == 0 else {}
    check("renamed file retains its earlier conflict resolution",
          renamed.returncode == 0
          and resolved in [entry["hash"] for entry in report.get("timeline", [])],
          renamed.stderr)


def check_clean_merge(root):
    repo = os.path.join(root, "clean-merge")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "Ada Archaeologist")
    git(repo, "config", "user.email", EMAIL)
    introduced = commit(repo, "2026-01-01T10:00:00+0000", "feat: add target", {
        "target.txt": "original\n",
    })
    main_branch = git(repo, "branch", "--show-current")
    git(repo, "checkout", "-qb", "topic")
    topic = commit(repo, "2026-01-02T10:00:00+0000", "fix: update target", {
        "target.txt": "updated\n", "helper.txt": "topic helper\n",
    })
    git(repo, "checkout", "-q", main_branch)
    git(repo, "merge", "--no-ff", "topic", "-m", "Merge pull request #7")

    result = run(repo, "--json", file_path="target.txt")
    check("clean merge: report exits cleanly", result.returncode == 0, result.stderr)
    if result.returncode != 0:
        return
    report = json.loads(result.stdout)
    check("clean merge: timeline contains only original file changes",
          [entry["hash"] for entry in report["timeline"]] == [introduced, topic])
    check("clean merge: companion co-change count is not inflated",
          report["co_changed"] == [], str(report["co_changed"]))
    check("clean merge: merge-only intent does not enter the report",
          not any(signal["evidence"] == "#7" for signal in report["intent_signals"]))


def main():
    root = tempfile.mkdtemp(prefix="commit-archaeologist-eval-")
    try:
        repo, expected_hashes = build_repo(root)

        print("line-range report:")
        result = run(repo, "--lines", "1-7", "--json")
        check("script exits cleanly", result.returncode == 0, result.stderr)
        if result.returncode != 0:
            return 1
        report = json.loads(result.stdout)

        check(
            "region identifies the requested lines",
            report["region"]["file"] == "src/calculator.py"
            and report["region"]["lines"] == {"start": 1, "end": 7},
            str(report.get("region")),
        )
        check(
            "introducing commit is the first commit",
            report["introduced_by"]["hash"] == expected_hashes[0],
            report["introduced_by"]["hash"],
        )
        timeline_hashes = [entry["hash"] for entry in report["timeline"]]
        check(
            "timeline is oldest to newest",
            timeline_hashes == expected_hashes,
            str(timeline_hashes),
        )
        check(
            "commit categories follow message intent",
            [entry["category"] for entry in report["timeline"]]
            == ["feat", "refactor", "fix"],
        )
        co_changed = {entry["file"]: entry for entry in report["co_changed"]}
        check(
            "helper is detected as a repeated co-change",
            co_changed.get("src/helpers.py", {}).get("count") == 2,
            str(report["co_changed"]),
        )
        check(
            "one-off neighboring files stay below the threshold",
            "docs/decision.md" not in co_changed,
            str(report["co_changed"]),
        )
        single_commit = run(repo, "--json", file_path="docs/decision.md")
        single_commit_report = (
            json.loads(single_commit.stdout) if single_commit.returncode == 0 else {}
        )
        check(
            "single-commit history has no repeated co-changes",
            single_commit.returncode == 0
            and single_commit_report.get("co_changed") == []
            and single_commit_report.get("region", {}).get("co_change_threshold") == 2,
            single_commit.stderr or str(single_commit_report),
        )
        signal_types = {entry["type"] for entry in report["intent_signals"]}
        check("workaround signal is present", "workaround" in signal_types)
        check("temporary signal is present", "temporary" in signal_types)
        check("issue reference signal is present", "issue_reference" in signal_types)
        check(
            "blame authorship is summarized",
            any(
                author["email"] == EMAIL and author["current_lines"] == 7
                for author in report["authors"]
            ),
            str(report["authors"]),
        )

        repeat = run(repo, "--lines", "1-7", "--json")
        check("JSON output is deterministic", repeat.stdout == result.stdout)

        print("file-wide rename and error behavior:")
        git(repo, "mv", "src/calculator.py", "src/arithmetic.py")
        git(repo, "commit", "-m", "refactor: rename calculator module")
        renamed = git(repo, "rev-parse", "HEAD")
        file_result = run(repo, "--json", file_path="src/arithmetic.py")
        file_report = json.loads(file_result.stdout) if file_result.returncode == 0 else {}
        check("file-wide mode exits cleanly", file_result.returncode == 0, file_result.stderr)
        check(
            "file-wide mode uses follow history",
            file_report.get("region", {}).get("mode") == "file"
            and [entry["hash"] for entry in file_report.get("timeline", [])]
            == expected_hashes + [renamed],
        )
        check(
            "a target's old name is not reported as a co-change",
            all(
                entry["file"] != "src/calculator.py"
                for entry in file_report.get("co_changed", [])
            ),
            str(file_report.get("co_changed")),
        )

        invalid = run(
            repo, "--lines", "7-1", "--json", file_path="src/arithmetic.py",
        )
        check("invalid line range fails", invalid.returncode != 0)
        check(
            "invalid line range explains the problem without a traceback",
            "line range" in invalid.stderr.lower() and "traceback" not in invalid.stderr.lower(),
            invalid.stderr,
        )

        print("merge conflict resolution:")
        check_merge_resolution(root)
        print("clean merge:")
        check_clean_merge(root)

        print("renames, shallow clones, and git settings:")
        check_head_file(root)
        check_line_range_after_rename(root)
        check_shallow_clone(root)
        check_one_author_under_two_names(root)
        check_signed_commit(root)
        if os.name != "nt":
            check_path_through_link(root)

        print("quoted filenames:")
        check_literal_pathspecs(root)
        check_quoted_paths(
            root, "unicode", "src/café.py", "src/résumé.py", "docs/使用说明.md",
        )
        if os.name != "nt":
            check_quoted_paths(
                root, "control-characters", "src/tab\tand\nnewline.py",
                'src/quote"and\\slash\r.py', "docs/notes\tand\r\n.md",
            )

        print()
        if all(checks):
            print("PASS - %d/%d checks" % (len(checks), len(checks)))
            return 0
        print("FAIL - %d/%d checks passed" % (sum(checks), len(checks)))
        return 1
    finally:
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
