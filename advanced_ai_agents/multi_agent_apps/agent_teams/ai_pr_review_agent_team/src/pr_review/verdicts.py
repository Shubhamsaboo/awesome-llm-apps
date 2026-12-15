"""Where the Engineer leaves verdicts and the Product Manager waits for the finished review.

OpenBot's handoff (`message_bot`) is one-way: the Engineer's answer lands in the conversation later
and nothing wakes the Product Manager. So the Engineer records each verdict here, on this service,
and marks the review done; the Product Manager's `wait_for_review` returns when it does. The Product
Manager's run stays open the whole time, so it can show the board while the person is watching.

One Cloud Run instance (--max-instances 1), so module state is shared by every Bot's run.
"""

import asyncio
import time

STATE: dict = {"verdicts": {}, "done_at": 0.0}


def record_verdict(pr_number: int, verdict: str, title: str, author: str, url: str,
                   ci: str, checked: str, note: str = "") -> dict:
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
    """
    STATE["verdicts"][int(pr_number)] = {
        "number": int(pr_number), "verdict": verdict.upper().split()[0], "title": title,
        "author": author, "url": url, "ci": ci, "checked": checked, "note": note, "at": time.time(),
    }
    return {"recorded": True}


def mark_review_done() -> dict:
    """Mark the review finished, after you recorded a verdict for every PR."""
    STATE["done_at"] = time.time()
    return {"done": True}


async def wait_for_review(max_minutes: int = 45) -> dict:
    """Wait until the Engineer finishes this review, then return every verdict it recorded.

    Call it once, right after handing the review to the Engineer. It can take many minutes.

    Args:
        max_minutes: Most minutes to wait. Default 45.
    """
    start = time.time()
    deadline = time.monotonic() + max_minutes * 60
    while STATE["done_at"] < start and time.monotonic() < deadline:
        await asyncio.sleep(15)
    verdicts = [{k: v for k, v in x.items() if k != "at"}
                for x in STATE["verdicts"].values() if x["at"] >= start]
    return {"finished": STATE["done_at"] >= start, "verdicts": sorted(verdicts, key=lambda x: -x["number"])}
