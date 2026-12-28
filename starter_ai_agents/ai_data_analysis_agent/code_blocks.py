"""Extract ordered Python snippets from a model's Markdown response."""

import re
from textwrap import dedent


# str.splitlines() would also split on characters that are legal inside Python strings.
_NEWLINE = re.compile(r"\r\n?|\n")
_LIST_ITEM = re.compile(r" {0,3}(?:[-+*]|[0-9]{1,9}[.)])(?: {1,4}(?! )| |$)")
_FENCE = re.compile(r" {0,3}(?P<fence>`{3,}(?!.*`)|~{3,})(?P<info>.*)")


def match_code_blocks(llm_response: str) -> str:
    """Join complete Python blocks in response order for review."""
    if not isinstance(llm_response, str):
        return ""

    snippets = []
    items = [0]  # Content columns of the enclosing list items.
    opening, base, code = None, 0, []
    for line in _NEWLINE.split(llm_response):
        text = line.expandtabs(4).rstrip(" ")
        body = text.lstrip(" ")
        indent = len(text) - len(body)
        if opening:
            fence = opening["fence"]
            if indent <= base + 3 and body.startswith(fence) and not body.strip(fence[0]):
                source = "\n".join(code)
                if opening["info"].strip().lower() in ("python", "py") and source.strip():
                    snippets.append(dedent(source).strip("\n"))
                opening = None
                continue
            if not body or indent >= base:
                code.append(line)
                continue
        elif not body:
            continue

        # Track all languages so quoted Python fences remain literal text.
        while indent < items[-1]:
            items.pop()
        while item := _LIST_ITEM.match(text, items[-1]):
            items.append(item.end() + (item.end() == len(text)))
        match = _FENCE.match(text, items[-1])
        if match:
            opening, base, code = match, items[-1], []
        elif opening:
            # Models often forget to indent code inside a list item.
            code.append(line)
    return "\n\n".join(snippets)
