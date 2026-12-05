from datetime import datetime, timedelta
from types import ModuleType
from unittest.mock import patch

from icalendar import Calendar
import pytest

# The calendar exporter does not call the optional search adapter. Isolate that
# adapter so the unit tests do not depend on its Agno version-specific import.
search_adapter = ModuleType("agno.tools.googlesearch")
search_adapter.GoogleSearchTools = object
with patch.dict("sys.modules", {"agno.tools.googlesearch": search_adapter}):
    from app import generate_ics_content


@pytest.mark.parametrize("itinerary, count", [
    ("A museum visit and dinner.", 1),
    ("Day 1: Museum\nDay 2: Park", 2),
])
def test_exported_events_have_distinct_identifiers_and_utc_timestamps(itinerary, count):
    start = datetime(2026, 12, 2, 15, 30)
    calendar = Calendar.from_ical(generate_ics_content(itinerary, start))
    events = calendar.walk("VEVENT")
    assert len(events) == count
    identifiers = [str(event["UID"]) for event in events]
    assert all(identifiers)
    assert len(set(identifiers)) == count
    for index, event in enumerate(events):
        assert event.decoded("DTSTAMP").utcoffset() == timedelta(0)
        assert event.decoded("DTSTART") == start.date() + timedelta(days=index)
        assert event.decoded("DTEND") == start.date() + timedelta(days=index + 1)


def test_independent_exports_do_not_reuse_event_identity():
    first = Calendar.from_ical(generate_ics_content("First trip"))
    second = Calendar.from_ical(generate_ics_content("Different trip"))
    assert first.walk("VEVENT")[0]["UID"] != second.walk("VEVENT")[0]["UID"]


@pytest.mark.parametrize("itinerary", ["A day in the city", "Day 1: Museum\nDay 2: Park"])
def test_creation_timestamp_is_utc_even_without_an_explicit_start(itinerary):
    calendar = Calendar.from_ical(generate_ics_content(itinerary))
    assert all(event.decoded("DTSTAMP").utcoffset() == timedelta(0)
               for event in calendar.walk("VEVENT"))
