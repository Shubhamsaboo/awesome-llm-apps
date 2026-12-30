"""Offline tests. HTTP is mocked, so no API key or network is needed."""

import json
from datetime import date
from pathlib import Path

import httpx
import pytest
from icalendar import Calendar
from ollama import Client
from streamlit.testing.v1 import AppTest

import itinerary
from itinerary import Day, Itinerary, build_agents, plan_trip, to_ics

APP = str(Path(__file__).with_name("travel_agent.py"))
START = date(2027, 1, 31)  # Crosses a month boundary.


def make_plan(days=2):
    return Itinerary(
        summary="A short trip",
        days=[Day(title=f"Stop {n}", morning="On Day 1 we rest", afternoon="Café; tram, 28", evening="Fado") for n in range(1, days + 1)],
    )


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.setenv("AGNO_TELEMETRY", "false")
    monkeypatch.setattr("dotenv.load_dotenv", lambda *args, **kwargs: False)
    for name in ("OPENAI_API_KEY", "OPENAI_MODEL", "OPENAI_BASE_URL", "OLLAMA_MODEL", "OLLAMA_API_KEY"):
        monkeypatch.delenv(name, raising=False)


def openai_agents(replies):
    """Build the real agents and answer each Responses API call with the next reply."""
    requests, queue = [], list(replies)

    def respond(request):
        requests.append((request.url.path, json.loads(request.content)))
        reply = queue.pop(0)
        if isinstance(reply, int):
            return httpx.Response(reply, json={"error": {"message": "bad key", "type": "invalid_request_error"}})
        return httpx.Response(200, json={
            "id": "resp_1", "object": "response", "created_at": 0, "status": "completed", "model": "gpt-6-luna",
            "parallel_tool_calls": True, "tool_choice": "auto", "tools": [],
            "output": [{"id": "msg_1", "type": "message", "status": "completed", "role": "assistant",
                        "content": [{"type": "output_text", "text": reply, "annotations": []}]}],
        })

    agents = build_agents("OpenAI", "offline-key")
    for agent in agents:
        agent.model.http_client = httpx.Client(transport=httpx.MockTransport(respond))
    return agents, requests


def test_research_reaches_the_planner_and_returns_typed_days():
    agents, requests = openai_agents(["Visit [Belém](https://example.com)", make_plan().model_dump_json()])
    research, plan = plan_trip(*agents, "Lisbon", 2, START)
    assert "Belém" in research and plan == make_plan()
    (path, search), (_, planning) = requests
    assert path == "/v1/responses"
    assert search["tools"] == [{"type": "web_search"}] and search["max_tool_calls"] == 5
    assert not planning.get("tools") and "max_tool_calls" not in planning
    assert planning["text"]["format"]["type"] == "json_schema"
    assert "https://example.com" in json.dumps(planning["input"], ensure_ascii=False)


def test_provider_error_stops_before_planning():
    agents, requests = openai_agents([401])
    with pytest.raises(RuntimeError, match="Researcher failed: bad key"):
        plan_trip(*agents, "Lisbon", 2, START)
    assert len(requests) == 1


@pytest.mark.parametrize("reply, message", [
    (make_plan(1).model_dump_json(), "Asked for 2 days but the planner returned 1"),
    ("not json", "did not return a valid itinerary"),
])
def test_bad_plans_are_rejected(reply, message):
    agents, _ = openai_agents(["notes", reply])
    with pytest.raises(RuntimeError, match=message):
        plan_trip(*agents, "Lisbon", 2, START)


@pytest.mark.parametrize("provider, variable, default", [
    ("OpenAI", "OPENAI_MODEL", "gpt-6-luna"),
    ("Ollama (local)", "OLLAMA_MODEL", "qwen3.5"),
])
@pytest.mark.parametrize("value", [None, "  ", " custom "])
def test_models_are_configurable(monkeypatch, provider, variable, default, value):
    if value is not None:
        monkeypatch.setenv(variable, value)
    expected = (value or "").strip() or default
    assert [agent.model.id for agent in build_agents(provider, "k")] == [expected, expected]


def test_calendar_has_one_full_day_event_per_day():
    events = Calendar.from_ical(to_ics(make_plan(), START)).walk("VEVENT")
    assert [(e["dtstart"].dt, e["dtend"].dt) for e in events] == [
        (date(2027, 1, 31), date(2027, 2, 1)), (date(2027, 2, 1), date(2027, 2, 2))]
    assert [str(e["summary"]) for e in events] == ["Day 1: Stop 1", "Day 2: Stop 2"]
    assert len({str(e["uid"]) for e in events}) == 2
    assert "Café; tram, 28" in str(events[0]["description"])


def test_trips_starting_on_the_same_date_have_distinct_calendar_events():
    def event_ids(city):
        plan = make_plan()
        plan.days[0].title = f"Arrival in {city}"
        events = Calendar.from_ical(to_ics(plan, START)).walk("VEVENT")
        return {str(event["uid"]) for event in events}

    assert event_ids("Lisbon").isdisjoint(event_ids("Kyoto"))


def submit(monkeypatch, plan_trip_stub, destination="Lisbon", key="offline-key"):
    monkeypatch.setattr(itinerary, "plan_trip", plan_trip_stub)
    app = AppTest.from_file(APP, default_timeout=30).run()
    if key:
        app.sidebar.text_input[0].input(key).run()
    app.main.text_input[0].input(destination)
    app.main.button[0].click().run()
    assert not app.exception
    return app


def test_app_keeps_the_plan_across_reruns(monkeypatch):
    calls = []
    app = submit(monkeypatch, lambda *args: calls.append(args) or ("notes", make_plan(3)))
    download_url = app.download_button[0].url
    app.download_button[0].click().run()
    app.run()
    assert len(calls) == 1
    assert app.download_button[0].url == download_url
    assert [item.value for item in app.subheader] == ["Day 1: Stop 1", "Day 2: Stop 2", "Day 3: Stop 3"]


@pytest.mark.parametrize("destination, key, message", [
    ("  ", "k", "Enter a destination."),
    ("Lisbon", None, "Enter your OpenAI API key in the sidebar."),
    ("Lisbon", "   ", "Enter your OpenAI API key in the sidebar."),
])
def test_app_asks_for_missing_input(monkeypatch, destination, key, message):
    app = submit(monkeypatch, lambda *args: pytest.fail("agents ran"), destination, key)
    assert [item.value for item in app.warning] == [message]


def test_app_shows_errors_without_a_plan(monkeypatch):
    def fail(*args):
        raise RuntimeError("Researcher failed: bad key")

    app = submit(monkeypatch, fail)
    assert "bad key" in app.error[0].value and not app.subheader


def test_local_mode_needs_no_key(monkeypatch):
    monkeypatch.setattr(itinerary, "plan_trip", lambda *args: ("notes", make_plan()))
    app = AppTest.from_file(APP, default_timeout=30).run()
    app.sidebar.radio[0].set_value("Ollama (local)").run()
    assert not app.sidebar.text_input
    app.main.text_input[0].input("Lisbon")
    app.main.button[0].click().run()
    assert not app.exception and not app.warning and len(app.subheader) == 2


GUIDE = {"query": {"pages": [{"fullurl": "https://en.wikivoyage.org/wiki/Lisbon", "extract": "Intro " * 9000 + "\n\n\n== Get in ==\nAirport\n\n\n== See ==\n=== Belém ===\nTower" + "." * 9000}]}}


def local_agents(monkeypatch, guide):
    """Real agents: the model asks for the Lisbon guide, writes notes, then plans."""
    call = {"function": {"name": "search_wikivoyage", "arguments": {"place": "Lisbon"}}}
    messages = [{"content": "", "tool_calls": [call]}, {"content": "notes"}, {"content": make_plan().model_dump_json()}]
    requests = []

    def respond(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={"model": "qwen3.5", "created_at": "2027-01-01T00:00:00Z", "done": True,
                                         "message": {"role": "assistant", **messages.pop(0)}})

    monkeypatch.setattr(itinerary.httpx, "get", lambda url, **kwargs: httpx.Response(
        guide if isinstance(guide, int) else 200, json={} if isinstance(guide, int) else guide,
        request=httpx.Request("GET", url)))
    agents = build_agents("Ollama (local)")
    for agent in agents:
        agent.model.client = Client(transport=httpx.MockTransport(respond))
    return agents, requests


def test_local_agents_read_the_guide_then_send_a_schema(monkeypatch):
    agents, requests = local_agents(monkeypatch, GUIDE)
    assert plan_trip(*agents, "Lisbon", 2, START) == ("notes", make_plan())
    first, second, planning = requests
    assert [tool["function"]["name"] for tool in first["tools"]] == ["search_wikivoyage"]
    assert first["options"]["num_ctx"] == 16384
    guide = second["messages"][-1]["content"]
    assert "https://en.wikivoyage.org/wiki/Lisbon" in guide and "Belém" in guide
    assert "Airport" not in guide and len(guide) < 8000
    assert not planning.get("tools") and "days" in planning["format"]["properties"]


@pytest.mark.parametrize("guide, message", [
    ({"batchcomplete": True}, "no guide for 'Lisbon'"),
    ({"query": {"pages": [{"fullurl": "https://en.wikivoyage.org/wiki/Lisbon", "extract": ""}]}}, "no guide for 'Lisbon'"),
    (503, "503"),
])
def test_failed_local_search_stops_before_planning(monkeypatch, guide, message):
    agents, requests = local_agents(monkeypatch, guide)
    with pytest.raises(RuntimeError, match=f"Researcher search failed: .*{message}"):
        plan_trip(*agents, "Lisbon", 2, START)
    assert all(request.get("format") is None for request in requests)
