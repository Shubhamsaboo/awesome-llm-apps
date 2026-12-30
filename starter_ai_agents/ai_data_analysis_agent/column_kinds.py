"""Tell identifier and date columns apart by their names, and read the dates."""

import re

import pandas as pd

# "OrderDate", "order_date", "Order Date" and "ORDER_DATE" all read as: order, date.
WORDS = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+")

IDENTIFIERS = {"id", "identifier", "uuid", "guid", "zip", "zipcode", "postcode", "sku", "ssn"}
IDENTIFIER_PAIRS = {
    ("zip", "code"), ("postal", "code"), ("post", "code"),
    ("id", "number"), ("id", "num"), ("id", "no"),
    ("account", "number"), ("account", "num"), ("account", "no"),
    ("acct", "number"), ("acct", "num"), ("acct", "no"),
}
# "is_updated" is a flag and "num_dates" is a count, whatever follows. So is "number_of_dates".
FLAG_OR_COUNT_STARTS = {"is", "has", "was", "had", "num", "n", "nunique", "cnt"}
# "date_count", "update_type" and "date_format" describe a date or an update. They do not hold one.
NOT_DATE_ENDS = {
    "count", "counts", "cnt", "nunique", "total",
    "flag", "flags", "indicator",
    "ids", "key", "keys", "code", "codes",
    "name", "names", "description", "desc", "note", "notes", "comment", "comments", "reason",
    "type", "format", "fmt", "status", "source", "range", "version",
}
# Words that contain "date" and never hold one. "update" is not here: "last_update" is a timestamp.
NOT_DATE_WORDS = {
    "candidate", "candidates", "mandate", "mandates", "dateline", "datelines",
    "validate", "invalidate", "consolidate", "liquidate", "accommodate",
}
# "created_at" and "ModifiedOn" are timestamps. "located_at" and "based_on" are not.
EVENTS = {
    "created", "updated", "modified", "deleted", "published", "posted", "started", "ended",
    "finished", "completed", "closed", "opened", "expired", "registered", "joined", "sent",
    "received", "delivered", "shipped", "paid", "processed", "cancelled", "canceled", "approved",
    "submitted", "resolved", "archived", "scheduled", "issued", "signed", "verified", "confirmed",
    "activated", "booked", "ordered", "purchased", "refunded", "logged", "recorded", "inserted",
    "changed", "edited", "accessed", "viewed", "seen", "reviewed", "merged", "released", "launched",
    "fulfilled", "returned",
}


def column_kind(name):
    """Return "identifier", "date" or None for a column name."""
    words = [word.lower() for word in WORDS.findall(str(name))]
    if not words or words[0] in FLAG_OR_COUNT_STARTS or words[:2] in (["count", "of"], ["number", "of"]):
        return None
    last, pair = words[-1], tuple(words[-2:])
    if last in IDENTIFIERS or pair in IDENTIFIER_PAIRS:
        # "count_customer_id" counts customers.
        return None if words[0] == "count" else "identifier"
    if last in NOT_DATE_ENDS or (last == "by" and "date" not in words):
        return None  # "updated_by" names a person. "date_needed_by" is a date.
    dated = [word for word in words if "date" in word]
    if dated:
        return "date" if any(word not in NOT_DATE_WORDS for word in dated) else None
    if "date" in str(name).lower():
        return "date"  # Unusual capitals, such as "daTe", split the word.
    if last.endswith("timestamp") or pair == ("time", "stamp"):
        return "date"
    if last in {"at", "on"} and len(words) > 1 and words[-2] in EVENTS:
        return "date"
    return None


def read_dates(values):
    """Read a date column. A column that holds no dates is returned as it is."""
    present = values.dropna()
    if not present.empty and pd.api.types.is_numeric_dtype(present):
        return values  # pandas would count a number as nanoseconds since 1970.
    dates = pd.to_datetime(values, errors='coerce')
    # pandas can infer one precision from the first timestamp and drop the other.
    missing = values[dates.isna()].dropna()
    if not missing.empty and dates.notna().any():
        timestamps = missing[missing.astype(str).str.match(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:")]
        recovered = pd.to_datetime(timestamps, format="ISO8601", errors="coerce")
        if recovered.dtype == dates.dtype:
            dates = dates.fillna(recovered)
    return dates if present.empty or dates.notna().any() else values
