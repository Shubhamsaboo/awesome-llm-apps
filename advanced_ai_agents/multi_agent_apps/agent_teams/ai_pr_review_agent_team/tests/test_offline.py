"""Offline tests: no model, no GitHub, no OpenBot. Run with `uv run pytest -q`."""

import asyncio
import json
import re
import subprocess
from pathlib import Path

import httpx
import pytest

from pr_review import board_ui, github, security, verdicts


@pytest.fixture(autouse=True)
def fresh_reviews():
    verdicts.REVIEWS.clear()
    yield
    verdicts.REVIEWS.clear()


class FakeResponse:
    def __init__(self, data):
        self._data = data
        self.links = {}

    def json(self):
        return self._data


def _pr(number, title, labels=(), updated="2026-12-14T10:00:00Z"):
    return {
        "number": number, "title": title, "labels": [{"name": l} for l in labels],
        "user": {"login": f"user{number}"}, "html_url": f"https://github.com/o/r/pull/{number}",
        "updated_at": updated,
    }


def test_list_week_prs_puts_urgent_fixes_first_and_keeps_order_within_a_level(monkeypatch):
    items = [
        _pr(5, "Add a travel agent"),
        _pr(4, "fix: broken link in README"),
        _pr(3, "fix(security): escape the upload path"),
        _pr(2, "New RAG tutorial", labels=["bug"]),
        _pr(1, "Docs tweak"),
    ]
    seen = {}

    def fake_get(path, **params):
        seen.update(params, path=path)
        return FakeResponse({"items": items})

    monkeypatch.setattr(github, "_get", fake_get)
    out = github.list_week_prs(repo="o/r", days=7, limit=4)

    assert seen["path"] == "/search/issues"
    assert "repo:o/r is:pr is:open" in seen["q"] and "draft:false" in seen["q"]
    assert [p["number"] for p in out["prs"]] == [3, 2, 4, 5]
    assert [p["priority"] for p in out["prs"]] == ["high", "high", "medium", "normal"]


@pytest.mark.parametrize("title,labels,priority", [
    # A new app with "security" in its name is not an urgent fix.
    ("Add AI Security Audit Agent", (), "normal"),
    ("New vulnerability scanner app", (), "normal"),
    ("Repo hygiene: security headers in docs", (), "normal"),
    # Leading tags and CVE ids are.
    ("security: validate the slug", (), "high"),
    ("Security(upload): validate the slug", (), "high"),
    ("fix(security): validate the slug", (), "high"),
    ("[hotfix] restore the login page", (), "high"),
    ("Bump requests for CVE-2024-35195", (), "high"),
    ("Fix crash on empty upload", (), "medium"),
    ("fix(rag): wrong chunk size", (), "medium"),
    ("Fixture data for the travel agent", (), "normal"),
    # Labels match whole names only.
    ("Add a travel agent", ("bug",), "high"),
    ("Add a travel agent", ("Security",), "high"),
    ("Add a travel agent", ("debug",), "normal"),
    ("Add a travel agent", ("low-priority",), "normal"),
    ("Add a travel agent", ("priority",), "normal"),
])
def test_priority_matches_tags_and_whole_labels(title, labels, priority):
    assert github._priority(_pr(1, title, labels))[1] == priority


@pytest.mark.parametrize("status,hint", [
    (403, "rate limited"), (404, "not found"), (502, "GitHub had a problem"),
])
def test_github_errors_come_back_as_results(monkeypatch, status, hint):
    def failing_get(path, **params):
        request = httpx.Request("GET", f"https://api.github.com{path}")
        response = httpx.Response(status, request=request)
        raise httpx.HTTPStatusError("boom", request=request, response=response)

    monkeypatch.setattr(github, "_get", failing_get)
    for out in (github.list_week_prs(repo="o/r"), github.get_pr(7, repo="o/r")):
        assert str(status) in out["error"] and hint in out["error"]


def test_github_unreachable_comes_back_as_a_result(monkeypatch):
    def failing_get(path, **params):
        raise httpx.ConnectTimeout("slow")

    monkeypatch.setattr(github, "_get", failing_get)
    assert "Could not reach GitHub" in github.get_pr(7, repo="o/r")["error"]


def test_get_pr_reports_areas_and_failing_checks(monkeypatch):
    pr = {"title": "t", "user": {"login": "a"}, "html_url": "u", "base": {"ref": "main"},
          "head": {"sha": "abc"}, "additions": 3, "deletions": 1, "changed_files": 2}
    files = [{"filename": "rag_tutorials/x/app.py"}, {"filename": "README.md"}]
    checks = {"check_runs": [
        {"name": "lint", "status": "completed", "conclusion": "success"},
        {"name": "tests", "status": "completed", "conclusion": "failure"},
        {"name": "build", "status": "in_progress", "conclusion": None},
    ]}

    def fake_get(path, **params):
        if path.endswith("/files"):
            return FakeResponse(files)
        if "/check-runs" in path:
            return FakeResponse(checks)
        return FakeResponse(pr)

    monkeypatch.setattr(github, "_get", fake_get)
    out = github.get_pr(7, repo="o/r")
    assert out["areas"] == ["README.md", "rag_tutorials/x"]
    assert out["ci"] == {"total": 3, "failing": ["tests"], "pending": ["build"]}
    assert out["clone"] == {"repo_url": "https://github.com/o/r.git", "fetch_ref": "pull/7/head"}


def test_get_pr_includes_later_areas_and_checks_without_expanding_the_file_preview(monkeypatch):
    pr = {**_pr(7, "Fix charts"), "base": {"ref": "main"}, "head": {"sha": "abc"},
          "additions": 3, "deletions": 1, "changed_files": 101}
    files = [{"filename": f"docs/chart/{i}.md"} for i in range(100)]
    passed = [{"name": f"job-{i}", "status": "completed", "conclusion": "success"} for i in range(100)]
    last = [{"name": "render", "status": "completed", "conclusion": "failure"},
            {"name": "publish", "status": "queued", "conclusion": None}]

    def fake_get(path, **params):
        if path.endswith("/7"):
            return FakeResponse(pr)
        page = params.get("page", 1)
        assert page in (1, 2) and params["per_page"] == 100
        headers = {"Link": f'<https://api.github.com{path}?page=2>; rel="next"'} if page == 1 else {}
        if path.endswith("/files"):
            data = files if page == 1 else [{"filename": "apps/charts/main.py"}]
        else:
            assert path.endswith("/commits/abc/check-runs")
            data = {"check_runs": passed if page == 1 else last, "total_count": 102}
        return httpx.Response(200, json=data, headers=headers)

    monkeypatch.setattr(github, "_get", fake_get)
    out = github.get_pr(7, repo="o/r")
    assert out["ci"] == {"total": 102, "failing": ["render"], "pending": ["publish"]}
    assert out["areas"] == ["apps/charts", "docs/chart"]
    assert out["files"] == [f["filename"] for f in files[:60]]


@pytest.mark.parametrize("failure,hint", [("rate", "429"), ("limit", "check runs"), ("files", "files")])
def test_get_pr_does_not_report_partial_results(monkeypatch, failure, hint):
    if failure == "limit":
        monkeypatch.setattr(github, "MAX_PAGES", 1)

    def fake_get(path, **params):
        if path.endswith("/7"):
            return FakeResponse({"head": {"sha": "abc"}, "changed_files": 1})
        if path.endswith("/files"):
            return FakeResponse([] if failure == "files" else [{"filename": "main.py"}])
        if params["page"] == 2:
            assert failure == "rate"
            request = httpx.Request("GET", f"https://api.github.com{path}")
            httpx.Response(429, request=request).raise_for_status()
        return httpx.Response(200, json={"check_runs": [{"name": "build", "status": "completed"}]},
                              headers={"Link": f'<https://api.github.com{path}?page=2>; rel="next"'})

    monkeypatch.setattr(github, "_get", fake_get)
    assert hint in github.get_pr(7, repo="o/r")["error"]


def _run_review(monkeypatch, while_waiting, max_minutes=1):
    """Start a review, then run wait_for_review with `while_waiting` standing in for the Engineer."""
    review_id = verdicts.start_review()["review_id"]

    async def run():
        async def fake_sleep(_):
            while_waiting(review_id)

        monkeypatch.setattr(verdicts.asyncio, "sleep", fake_sleep)
        return await verdicts.wait_for_review(review_id, max_minutes=max_minutes)

    return review_id, asyncio.run(run())


def test_wait_for_review_returns_this_reviews_verdicts(monkeypatch):
    other = verdicts.start_review()["review_id"]
    verdicts.record_verdict(1, "pass", "other review", "a", "u", "green", "x", review_id=other)
    verdicts.record_verdict(2, "pass", "no review", "a", "u", "green", "x")

    def engineer(rid):
        verdicts.record_verdict(9, "fail because tests", "t", "a", "u", "green", "tests", "broke", review_id=rid)
        verdicts.record_verdict(10, "PASS", "t", "a", "u", "green", "tests", review_id=rid)
        verdicts.mark_review_done(rid)

    _, out = _run_review(monkeypatch, engineer)
    assert out["finished"] is True and out["pending"] == []
    assert [(v["number"], v["verdict"]) for v in out["verdicts"]] == [(10, "PASS"), (9, "FAIL")]


def test_a_finished_review_does_not_end_a_later_ones_wait(monkeypatch):
    earlier = verdicts.start_review()["review_id"]
    verdicts.mark_review_done(earlier)
    sleeps = []

    def engineer(rid):
        sleeps.append(rid)
        if len(sleeps) == 3:
            verdicts.mark_review_done(rid)

    _, out = _run_review(monkeypatch, engineer)
    assert len(sleeps) == 3 and out["finished"] is True


def test_wait_reports_pending_prs_when_time_runs_out():
    rid = verdicts.start_review()["review_id"]
    verdicts.expect_prs(rid, [3, 2, 1])
    verdicts.record_verdict(3, "PASS", "t", "a", "u", "green", "tests", review_id=rid)

    out = asyncio.run(verdicts.wait_for_review(rid, max_minutes=0))
    assert out["finished"] is False
    assert [v["number"] for v in out["verdicts"]] == [3] and out["pending"] == [2, 1]


def test_list_week_prs_notes_the_reviews_prs(monkeypatch):
    monkeypatch.setattr(github, "_get", lambda path, **p: FakeResponse({"items": [_pr(4, "a"), _pr(3, "b")]}))
    rid = verdicts.start_review()["review_id"]
    github.list_week_prs(repo="o/r", review_id=rid)
    assert verdicts.REVIEWS[rid]["expected"] == [4, 3]
    assert "No review" in github.list_week_prs(repo="o/r", review_id="nope")["error"]


@pytest.mark.parametrize("verdict", ["", "   ", "maybe"])
def test_record_verdict_refuses_a_bad_verdict(verdict):
    out = verdicts.record_verdict(1, verdict, "t", "a", "u", "green", "x")
    assert "PASS, FAIL or BLOCKED" in out["error"]


def test_unknown_review_ids_are_refused():
    assert "No review" in verdicts.record_verdict(1, "PASS", "t", "a", "u", "green", "x", review_id="nope")["error"]
    assert "No review" in verdicts.mark_review_done("nope")["error"]
    assert "No review" in asyncio.run(verdicts.wait_for_review("nope"))["error"]


def test_a_tool_error_goes_back_to_the_model(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "offline-test")
    from pr_review import agents

    engineer = agents.build("engineer", client_tools=False)
    assert engineer.on_tool_error_callback is agents.tool_error_as_result

    class Tool:
        name = "get_pr"

    out = agents.tool_error_as_result(Tool(), {}, None, KeyError("head"))
    assert out == {"error": "get_pr failed: KeyError: 'head'"}
    assert agents.tool_error_as_result(Tool(), {}, None, asyncio.CancelledError()) is None


@pytest.mark.parametrize("header,ok", [
    ("Bearer s3cret", True), ("bearer s3cret", True), ("Bearer wrong", False),
    ("Basic s3cret", False), (None, False), ("", False),
])
def test_bot_key_check(monkeypatch, header, ok):
    monkeypatch.setenv("OPENBOT_AGENT_KEY", "s3cret")
    assert security.key_is_valid(header) is ok


def test_bot_key_check_refuses_everything_without_a_key(monkeypatch):
    monkeypatch.delenv("OPENBOT_AGENT_KEY", raising=False)
    assert security.key_is_valid("Bearer anything") is False


def test_board_passes_the_verdicts_through_and_sizes_to_the_tallest_lane():
    prs = [{"number": n, "title": "t", "author": "a", "verdict": "PASS"} for n in range(3)]
    prs.append({"number": 9, "title": "t", "author": "a", "verdict": "FAIL", "note": "n"})
    out = board_ui.pr_board_ui(prs, subtitle="awesome-llm-apps · 4 PRs")
    assert set(out) == {"initialHeight", "html", "css", "jsFunctions"}
    args = json.loads(out["jsFunctions"].split("\n", 1)[0].removeprefix("window.__args = ").rstrip(";"))
    assert args == {"prs": prs, "subtitle": "awesome-llm-apps · 4 PRs"}
    lanes = board_ui.HEAD_PX + 3 * board_ui.CARD_PX
    assert out["initialHeight"] == lanes + 60 and f"height: {lanes}px;" in out["css"]


def test_server_refuses_to_start_without_a_bot_key(monkeypatch):
    monkeypatch.setenv("OPENBOT_AGENT_KEY", "s3cret")  # the module builds one app on import
    monkeypatch.setenv("GEMINI_API_KEY", "offline-test")
    from pr_review import server

    monkeypatch.delenv("OPENBOT_AGENT_KEY")
    with pytest.raises(RuntimeError, match="OPENBOT_AGENT_KEY"):
        server.create_app()


def test_health_is_open_and_bot_paths_need_the_key(monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setenv("OPENBOT_AGENT_KEY", "s3cret")
    monkeypatch.setenv("GEMINI_API_KEY", "offline-test")
    from pr_review import server

    client = TestClient(server.create_app())
    health = client.get("/health").json()
    assert health == {"ok": True, "bots": ["/product-manager", "/engineer", "/reporter"]}
    run = {"threadId": "t", "runId": "r", "state": {}, "messages": [], "tools": [],
           "context": [], "forwardedProps": {}}
    assert client.post("/engineer", json=run).status_code == 401
    assert client.get("/engineer/capabilities").status_code == 401
    ok = client.get("/engineer/capabilities", headers={"Authorization": "Bearer s3cret"})
    assert ok.status_code == 200
    assert client.get("/tester/capabilities", headers={"Authorization": "Bearer s3cret"}).status_code == 404


# deploy.sh stores .env values as Cloud Run secrets. It must read them the way a local run does
# (`set -a; . ./.env`), so the comment that .env.example keeps after GITHUB_TOKEN never ends up in
# the secret. The test runs the script's own envval function in bash.
ENVVAL = re.search(r"^envval\(\) \{.*\}$", (Path(__file__).parent.parent / "deploy.sh").read_text(), re.M).group(0)


def _envval(tmp_path, env_text, name, shell_env=None):
    (tmp_path / ".env").write_text(env_text)
    out = subprocess.run(["bash", "-c", f'set -euo pipefail; {ENVVAL}; printf "[%s]" "$(envval {name})"'],
                         cwd=tmp_path, env={"PATH": "/usr/bin:/bin", **(shell_env or {})},
                         capture_output=True, text=True, check=True)
    return out.stdout


@pytest.mark.parametrize("env_text,value", [
    ("GITHUB_TOKEN=ghp_abc123                 # recommended: raises the GitHub API rate limit (deploy.sh stores it as a secret)\n", "ghp_abc123"),
    ("GITHUB_TOKEN=ghp_abc123\n", "ghp_abc123"),
    ('GITHUB_TOKEN="ghp_abc123"   # quoted\n', "ghp_abc123"),
    ("GITHUB_TOKEN='ghp_a#b'\n", "ghp_a#b"),
    ("export GITHUB_TOKEN=ghp_abc123\n", "ghp_abc123"),
    ("GITHUB_TOKEN=old\nGITHUB_TOKEN=new\n", "new"),
    ("# GITHUB_TOKEN=                 # recommended: raises the GitHub API rate limit\n", ""),
    ("GITHUB_TOKEN=                 # recommended: raises the GitHub API rate limit\n", ""),
    ("OPENBOT_AGENT_KEY=abc\n", ""),
    ("", ""),
])
def test_deploy_reads_env_values_like_a_local_run(tmp_path, env_text, value):
    assert _envval(tmp_path, env_text, "GITHUB_TOKEN") == f"[{value}]"


def test_deploy_ignores_a_token_set_only_in_the_shell(tmp_path):
    # A GITHUB_TOKEN exported in your terminal (for gh, say) must not be deployed by accident.
    assert _envval(tmp_path, "OPENBOT_AGENT_KEY=abc\n", "GITHUB_TOKEN", {"GITHUB_TOKEN": "personal"}) == "[]"
    assert _envval(tmp_path, "GITHUB_TOKEN=from_env_file\n", "GITHUB_TOKEN", {"GITHUB_TOKEN": "personal"}) == "[from_env_file]"


def test_deploy_reads_the_example_env_values(tmp_path):
    example = (Path(__file__).parent.parent / ".env.example").read_text()
    assert _envval(tmp_path, example, "PR_REPO") == "[Shubhamsaboo/awesome-llm-apps]"
    assert _envval(tmp_path, example, "GOOGLE_GENAI_USE_ENTERPRISE") == "[true]"
    assert _envval(tmp_path, example, "GITHUB_TOKEN") == "[]"
