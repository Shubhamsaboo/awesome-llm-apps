"""Extract ordered Python snippets from a model's Markdown response."""

import re
from textwrap import dedent


_FENCE = re.compile(
    r"^ {0,3}(?P<fence>`{3,}|~{3,})(?P<info>[^\r\n]*)(?:\r?\n|$)",
    re.MULTILINE,
)


def match_code_blocks(llm_response: str) -> str:
    """Join complete Python blocks in response order for review."""
    if not isinstance(llm_response, str):
        return ""

    snippets = []
    opening = None
    for match in _FENCE.finditer(llm_response):
        fence = match["fence"]
        info = match["info"].strip(" \t")
        if opening is None:
            # Track all languages so quoted Python fences remain literal text.
            if fence.startswith("`") and "`" in info:
                continue
            opening = match
        elif not info and fence.startswith(opening["fence"]):
            if opening["info"].strip(" \t").lower() in ("python", "py"):
                code = llm_response[opening.end():match.start()]
                if code.strip():
                    snippets.append(dedent(code).strip("\r\n"))
            opening = None
    return "\n\n".join(snippets)
