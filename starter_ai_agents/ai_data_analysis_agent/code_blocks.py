"""Extract ordered Python snippets from a model's Markdown response."""

import re
from textwrap import dedent


_PYTHON_BLOCK = re.compile(
    r"^ {0,3}(?P<fence>(?P<mark>`|~)(?P=mark){2,})[ \t]*(?:python|py)[ \t]*\r?\n"
    r"(?P<code>.*?)^ {0,3}(?P=fence)(?P=mark)*[ \t]*(?=\r?$)",
    re.MULTILINE | re.DOTALL | re.IGNORECASE,
)


def match_code_blocks(llm_response: str) -> str:
    """Join every complete Python block in response order for one sandbox run."""
    if not isinstance(llm_response, str):
        return ""
    return "\n\n".join(
        dedent(match.group("code")).strip("\r\n")
        for match in _PYTHON_BLOCK.finditer(llm_response)
        if match.group("code").strip()
    )
