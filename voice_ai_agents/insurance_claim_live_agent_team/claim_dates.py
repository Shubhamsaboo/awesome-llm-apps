"""Calendar-date parsing shared by intake validation and policy-period checks."""

from datetime import datetime
import re


def parse_claim_date(value: str) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None

    cleaned = re.sub(r"(\d+)(st|nd|rd|th)", r"\1", text, flags=re.IGNORECASE)
    for fmt in (
        "%Y-%m-%d", "%m/%d/%Y", "%m-%d-%Y", "%B %d, %Y",
        "%b %d, %Y", "%B %d %Y", "%b %d %Y",
    ):
        try:
            return datetime.strptime(cleaned, fmt)
        except ValueError:
            continue
    return None
