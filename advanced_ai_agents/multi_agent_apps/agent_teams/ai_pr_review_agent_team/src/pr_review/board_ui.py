"""Builds the PR review board for CopilotKit's Open Generative UI (`generateSandboxedUi`).

A component published in OpenBot's Playground renders in a frame fixed at 200px, so a tall board is
cut off. `generateSandboxedUi` takes its own `initialHeight`, so the board is drawn through it
instead. The markup lives in `board/`.
"""

import json
from pathlib import Path

HERE = Path(__file__).parent / "board"
CARD_PX, HEAD_PX = 150, 90


def pr_board_ui(prs: list[dict], subtitle: str = "") -> dict:
    """Build the PR review board. Pass the result's fields unchanged to generateSandboxedUi.

    Args:
        prs: One object per PR with number, title, author, verdict (PASS, FAIL or BLOCKED), ci
            (for example "green"), checked (a few plain words on what was tested) and, for FAIL or
            BLOCKED, note (one plain sentence on why).
        subtitle: One short line, for example "awesome-llm-apps · 10 PRs · Dec 10".
    """
    tallest = max([sum(1 for p in prs if str(p.get("verdict", "")).upper().startswith(k))
                   for k in ("PASS", "FAIL", "BLOCKED")] + [1])
    lanes_px = min(HEAD_PX + tallest * CARD_PX, 760)
    css = (HERE / "board.css").read_text().replace("height: 380px;", f"height: {lanes_px}px;")
    args = {"prs": prs, "subtitle": subtitle}
    return {
        "initialHeight": lanes_px + 60,
        "html": (HERE / "board.html").read_text(),
        "css": css,
        "jsFunctions": f"window.__args = {json.dumps(args)};\n" + (HERE / "board.js").read_text(),
    }
