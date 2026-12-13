"""Identify itinerary day sections without splitting references inside prose."""

import re


_DAY_HEADING = re.compile(
    r"^[ \t]*(?:(?:[-*+]|\d+[.)])[ \t]+)?(?:#{1,6}[ \t]+)?"
    r"(?P<bold>\*\*|__)?Day[ \t]+(?P<day>[1-9]\d*)"
    r"(?P<label_close>\*\*|__)?(?:[ \t]*[:\u2013\u2014-][ \t]*|[ \t]+|(?=\r?$))",
    re.MULTILINE | re.IGNORECASE,
)


def parse_itinerary_days(plan_text: str) -> list[tuple[int, str]]:
    headings = list(_DAY_HEADING.finditer(plan_text))
    days = []
    for index, heading in enumerate(headings):
        end = headings[index + 1].start() if index + 1 < len(headings) else len(plan_text)
        content = plan_text[heading.end():end].strip()
        marker = heading.group('bold')
        if marker and not heading.group('label_close'):
            first_line, newline, rest = content.partition('\n')
            title = first_line.rstrip('\r').rstrip()
            if title.endswith(marker):
                first_line = title[:-len(marker)].rstrip() + ('\r' if first_line.endswith('\r') else '')
                content = first_line + newline + rest
        days.append((int(heading.group('day')), content))
    return days
