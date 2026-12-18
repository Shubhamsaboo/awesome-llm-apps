"""Where the Engineer leaves verdicts and the Product Manager waits for the finished review.

OpenBot's handoff (`message_bot`) is one-way: the Engineer's answer lands in the conversation later
and nothing wakes the Product Manager. So the Product Manager opens a review with `start_review`,
passes its id to the Engineer, and waits on it with `wait_for_review`. The Engineer records each
verdict under that id and marks the review done. The Product Manager's run stays open the whole
time, so it can show the board while the person is watching.

Each review keeps its own verdicts, so two reviews running at once never mix, and a review that
starts after an earlier one finished waits for its own Engineer.

One Cloud Run instance (--max-instances 1), so module state is shared by every Bot's run.
"""

import asyncio
import secrets
import time

VERDICTS = ("PASS", "FAIL", "BLOCKED")
# Kept just under the server's execution_timeout_seconds (3300), so the Product Manager still has
# time to hand off to the Reporter and draw the board after the wait.
DEFAULT_WAIT_MINUTES = 50
KEEP_SECONDS = 24 * 3600

# review id -> {"started": float, "expected": [int], "verdicts": {number: dict}, "done": bool}
# The "" review holds verdicts recorded without an id, for example when someone asks the Engineer
# directly; nothing waits on it.
REVIEWS: dict[str, dict] = {}


def _new_review() -> dict:
    return {"started": time.time(), "expected": [], "verdicts": {}, "done": False}


def _find(review_id: str) -> dict | None:
    review_id = (review_id or "").strip()
    if not review_id:
        return REVIEWS.setdefault("", _new_review())
    return REVIEWS.get(review_id)


def _unknown(review_id: str) -> dict:
    return {"error": f"No review with id {review_id!r}. Use the review id from the message you were sent."}


def start_review() -> dict:
    """Open a new review and get its id. Call it once, before handing the review to the Engineer."""
    now = time.time()
    for rid in [r for r, v in REVIEWS.items() if now - v["started"] > KEEP_SECONDS]:
        del REVIEWS[rid]
    review_id = secrets.token_hex(4)
    REVIEWS[review_id] = _new_review()
    return {"review_id": review_id}


def expect_prs(review_id: str, numbers: list[int]) -> dict | None:
    """Note which PRs a review covers, so the wait can say which are still pending.

    Returns an error result for an unknown review id, otherwise None.
    """
    review = _find(review_id)
    if review is None:
        return _unknown(review_id)
    review["expected"] = [int(n) for n in numbers]
    return None


def record_verdict(pr_number: int, verdict: str, title: str, author: str, url: str,
                   ci: str, checked: str, note: str = "", review_id: str = "") -> dict:
    """Record your verdict for one pull request.

    Args:
        pr_number: The pull request number.
        verdict: PASS, FAIL or BLOCKED.
        title: The pull request title.
        author: The pull request author's GitHub login.
        url: The pull request URL.
        ci: CI status on GitHub, for example "green".
        checked: What you checked, in a few plain words, for example "installed and app starts".
        note: For FAIL or BLOCKED, one plain sentence on what broke. Empty for PASS.
        review_id: The review id from the message that asked for the review. Empty if there was none.
    """
    words = (verdict or "").upper().split()
    if not words or words[0] not in VERDICTS:
        return {"error": f"verdict must be PASS, FAIL or BLOCKED, got {verdict!r}. Call record_verdict again."}
    review = _find(review_id)
    if review is None:
        return _unknown(review_id)
    review["verdicts"][int(pr_number)] = {
        "number": int(pr_number), "verdict": words[0], "title": title,
        "author": author, "url": url, "ci": ci, "checked": checked, "note": note,
    }
    return {"recorded": True}


def mark_review_done(review_id: str = "") -> dict:
    """Mark the review finished, after you recorded a verdict for every PR.

    Args:
        review_id: The review id from the message that asked for the review. Empty if there was none.
    """
    review = _find(review_id)
    if review is None:
        return _unknown(review_id)
    review["done"] = True
    return {"done": True}


async def wait_for_review(review_id: str, max_minutes: int = DEFAULT_WAIT_MINUTES) -> dict:
    """Wait until the Engineer finishes this review, then return every verdict it recorded.

    Call it once, right after handing the review to the Engineer. It can take many minutes.

    Args:
        review_id: The id start_review returned.
        max_minutes: Most minutes to wait. Default 50.
    """
    review = REVIEWS.get((review_id or "").strip())
    if review is None:
        return _unknown(review_id)
    deadline = time.monotonic() + max_minutes * 60
    while not review["done"] and time.monotonic() < deadline:
        await asyncio.sleep(15)
    recorded = review["verdicts"]
    pending = [n for n in review["expected"] if n not in recorded]
    return {
        "finished": review["done"],
        "verdicts": sorted(recorded.values(), key=lambda x: -x["number"]),
        "pending": pending,
    }
