"""Offline scoring for JEEBench math tutor responses."""

import re


_ANSWER = re.compile(
    r"\b(?:answers?|(?:correct|final)\s+options?)\s*(?:(?:is|are)\b\s*:?|[:=])",
    re.IGNORECASE,
)
_LABEL = r"(?:\([A-D]\)|\[[A-D]\]|[A-D]{1,4}\b)"
_FIRST = re.compile(rf"(?:[Oo]ptions?\s+)?({_LABEL})")
_MORE = re.compile(rf"(?:,|\band\b|&)\s*({_LABEL})")


def is_answer_correct(expected, response: str) -> bool:
    """Compare explicit option lists as sets; otherwise match a standalone token."""
    gold = str(expected).strip()
    if re.fullmatch(r"[A-D]{1,4}", gold):
        response = _ANSWER.split(response)[-1].strip()
        selection = re.split(r"[.!?;](?:\s|$)", response, maxsplit=1)[0]
        first = _FIRST.match(selection)
        if first:
            labels = [first.group(1), *_MORE.findall(selection, first.end())]
            selected = {letter for label in labels for letter in label.strip("()[]")}
            return selected == set(gold)

    pattern = rf"(?<![A-Za-z0-9.]){re.escape(gold)}(?![A-Za-z0-9]|\.\d)"
    return re.search(pattern, response) is not None
