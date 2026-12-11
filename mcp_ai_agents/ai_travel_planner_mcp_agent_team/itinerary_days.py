"""Identify itinerary day sections without splitting references inside prose."""

import re


_DAY_HEADING = re.compile(
    r"^[ \t]*(?:#{1,6}[ \t]+)?(?:\*\*|__)?Day[ \t]+([1-9]\d*)"
    r"(?:\*\*|__)?(?:[ \t]*[:\u2013\u2014-][ \t]*|[ \t]+|(?=\r?$))",
    re.MULTILINE | re.IGNORECASE,
)


def parse_itinerary_days(plan_text: str) -> list[tuple[int, str]]:
    headings = list(_DAY_HEADING.finditer(plan_text))
    days = []
    for index, heading in enumerate(headings):
        end = headings[index + 1].start() if index + 1 < len(headings) else len(plan_text)
        days.append((int(heading.group(1)), plan_text[heading.end():end].strip()))
    return days
