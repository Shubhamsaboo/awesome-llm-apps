"""Read-only GitHub lookups the Bots use. Public API, no token needed (GITHUB_TOKEN raises the limit)."""

import os
import re
from datetime import datetime, timedelta, timezone

import httpx

from pr_review.verdicts import expect_prs

DEFAULT_REPO = os.environ.get("PR_REPO", "Shubhamsaboo/awesome-llm-apps")
API = "https://api.github.com"
DEFAULT_LIMIT = int(os.environ.get("PR_LIMIT", "10"))
DEFAULT_DAYS = int(os.environ.get("PR_DAYS", "7"))

# Labels match whole names only, so "debug" is not "bug" and "low-priority" is not urgent.
URGENT_LABELS = {"security", "vulnerability", "bug", "critical", "regression", "hotfix",
                 "high-priority", "priority: high", "p0"}
# Titles match a leading tag ("security: ...", "fix(security): ...", "[hotfix] ...") or a CVE id,
# not the word anywhere: a new app called "Security Audit Agent" is not an urgent fix.
URGENT_TITLE = re.compile(
    r"^\s*(?:"
    r"\[(?:security|hotfix|regression)\]"
    r"|(?:security|hotfix|regression|vuln(?:erability)?)(?:\([^)]*\))?!?:"
    r"|fix\((?:security|regression|cve)[^)]*\)!?:"
    r")",
    re.IGNORECASE,
)
CVE_ID = re.compile(r"\bCVE-\d{4}-\d{4,}\b", re.IGNORECASE)
FIX_TITLE = re.compile(r"^\s*(?:fix(?:es|ed)?|bug(?:fix)?)\b", re.IGNORECASE)


def _priority(item: dict) -> tuple[int, str]:
    """Rank a PR: security/regression/bug fixes first, then other fixes, then the rest."""
    title = item["title"]
    labels = {l["name"].strip().lower() for l in item.get("labels", [])}
    if labels & URGENT_LABELS or URGENT_TITLE.search(title) or CVE_ID.search(title):
        return 0, "high"
    if FIX_TITLE.search(title):
        return 1, "medium"
    return 2, "normal"


def _github_error(e: httpx.HTTPError) -> dict:
    """Turn a failed GitHub call into a result the model can read and move past."""
    if isinstance(e, httpx.HTTPStatusError):
        code = e.response.status_code
        hint = {
            401: "the GITHUB_TOKEN was refused",
            403: "rate limited or forbidden (set GITHUB_TOKEN to raise the limit)",
            404: "not found: check the repo and the PR number",
            429: "rate limited (set GITHUB_TOKEN to raise the limit)",
        }.get(code, "GitHub had a problem" if code >= 500 else "the request was refused")
        return {"error": f"GitHub returned {code} for {e.request.url.path}: {hint}."}
    return {"error": f"Could not reach GitHub ({type(e).__name__}). Try again shortly."}


def _get(path: str, **params) -> httpx.Response:
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    r = httpx.get(f"{API}{path}", params=params, headers=headers, timeout=20)
    r.raise_for_status()
    return r


def list_week_prs(repo: str = DEFAULT_REPO, days: int = DEFAULT_DAYS, limit: int = DEFAULT_LIMIT,
                  review_id: str = "") -> dict:
    """List open pull requests updated in the last few days, most important first (then newest).

    Args:
        repo: "owner/name" of the GitHub repository, for example "Shubhamsaboo/awesome-llm-apps".
        days: How many days back to look. Default: PR_DAYS on the server (7).
        limit: Most PRs to return. Default: PR_LIMIT on the server (10).
        review_id: The review id from the message that asked for the review. Empty if there was none.
    """
    since = (datetime.now(timezone.utc) - timedelta(days=days)).date().isoformat()
    q = f"repo:{repo} is:pr is:open updated:>={since} draft:false"
    try:
        items = _get("/search/issues", q=q, sort="updated", order="desc", per_page=50).json()["items"]
    except httpx.HTTPError as e:
        return _github_error(e)
    items = sorted(items, key=lambda i: _priority(i)[0])[:limit]  # stable: newest first within a level
    unknown = expect_prs(review_id, [i["number"] for i in items])
    if unknown:
        return unknown
    return {
        "repo": repo,
        "since": since,
        "prs": [
            {"number": i["number"], "title": i["title"], "author": i["user"]["login"],
             "url": i["html_url"], "updated_at": i["updated_at"], "priority": _priority(i)[1]}
            for i in items
        ],
    }


def get_pr(number: int, repo: str = DEFAULT_REPO) -> dict:
    """Get one pull request: branch, size, changed files, the top-level folders it touches and its CI status.

    Args:
        number: The pull request number.
        repo: "owner/name" of the GitHub repository.
    """
    try:
        pr = _get(f"/repos/{repo}/pulls/{number}").json()
        files = _get(f"/repos/{repo}/pulls/{number}/files", per_page=100).json()
        checks = _get(f"/repos/{repo}/commits/{pr['head']['sha']}/check-runs", per_page=100).json()
    except httpx.HTTPError as e:
        return _github_error(e)
    paths = [f["filename"] for f in files]
    areas = sorted({"/".join(p.split("/")[:2]) if p.count("/") >= 2 else p.split("/")[0] for p in paths})
    runs = checks.get("check_runs", [])
    failing = [c["name"] for c in runs if c.get("conclusion") in ("failure", "timed_out", "cancelled")]
    pending = [c["name"] for c in runs if c.get("status") != "completed"]
    return {
        "number": number,
        "title": pr["title"],
        "author": pr["user"]["login"],
        "url": pr["html_url"],
        "base": pr["base"]["ref"],
        "head_sha": pr["head"]["sha"],
        "mergeable_state": pr.get("mergeable_state"),
        "additions": pr["additions"],
        "deletions": pr["deletions"],
        "changed_files": pr["changed_files"],
        "files": paths[:60],
        "areas": areas,
        "ci": {"total": len(runs), "failing": failing, "pending": pending},
        "clone": {
            "repo_url": f"https://github.com/{repo}.git",
            "fetch_ref": f"pull/{number}/head",
        },
    }
