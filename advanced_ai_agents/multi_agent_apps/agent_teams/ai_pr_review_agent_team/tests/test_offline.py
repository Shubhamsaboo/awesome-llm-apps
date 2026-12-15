"""Offline tests: no model, no GitHub, no OpenBot. Run with `uv run pytest -q`."""

import asyncio
import json

import pytest

from pr_review import board_ui, github, security, verdicts


class FakeResponse:
    def __init__(self, data):
        self._data = data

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
        _pr(3, "Patch security issue in upload"),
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


def test_wait_for_review_returns_only_this_runs_verdicts(monkeypatch):
    verdicts.STATE.update(verdicts={}, done_at=0.0)
    verdicts.record_verdict(1, "pass", "old", "a", "u", "green", "x")
    verdicts.STATE["verdicts"][1]["at"] = 0  # recorded before this review started

    async def run():
        async def fake_sleep(_):
            verdicts.record_verdict(9, "fail because tests", "t", "a", "u", "green", "tests", "broke")
            verdicts.record_verdict(10, "PASS", "t", "a", "u", "green", "tests")
            verdicts.mark_review_done()

        monkeypatch.setattr(verdicts.asyncio, "sleep", fake_sleep)
        return await verdicts.wait_for_review(max_minutes=1)

    out = asyncio.run(run())
    assert out["finished"] is True
    assert [(v["number"], v["verdict"]) for v in out["verdicts"]] == [(10, "PASS"), (9, "FAIL")]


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
    assert health["bots"] == ["/product-manager", "/engineer", "/reporter"]
    run = {"threadId": "t", "runId": "r", "state": {}, "messages": [], "tools": [],
           "context": [], "forwardedProps": {}}
    assert client.post("/engineer", json=run).status_code == 401
    assert client.get("/engineer/capabilities").status_code == 401
    ok = client.get("/engineer/capabilities", headers={"Authorization": "Bearer s3cret"})
    assert ok.status_code == 200
