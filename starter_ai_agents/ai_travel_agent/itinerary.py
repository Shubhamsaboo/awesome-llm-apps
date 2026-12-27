"""Research a trip, plan it day by day, and export it as a calendar."""

import os
import re
from datetime import date, datetime, timedelta, timezone

import httpx
from agno.agent import Agent
from agno.models.ollama import Ollama
from agno.models.openai import OpenAIResponses
from agno.run.base import RunStatus
from icalendar import Calendar, Event
from pydantic import BaseModel


class Day(BaseModel):
    title: str
    morning: str
    afternoon: str
    evening: str


class Itinerary(BaseModel):
    summary: str
    days: list[Day]


def search_wikivoyage(place: str) -> str:
    """Return the Wikivoyage travel guide for a city or region.

    Args:
        place: Place name only, for example "Lisbon".
    """
    place = place.strip()
    if not place:
        raise ValueError("Provide a place name to search on Wikivoyage.")
    response = httpx.get(
        "https://en.wikivoyage.org/w/api.php",
        params={
            "action": "query", "format": "json", "formatversion": 2,
            "generator": "search", "gsrsearch": place, "gsrlimit": 1,
            "prop": "extracts|info", "explaintext": 1, "inprop": "url",
        },
        headers={"User-Agent": "ai-travel-agent-tutorial/1.0"},
        timeout=20,
    )
    response.raise_for_status()
    pages = response.json().get("query", {}).get("pages", [])
    extract = (pages[0].get("extract") or "").strip() if pages else ""
    if not extract:
        raise ValueError(f"Wikivoyage has no guide for {place!r}.")
    # Guides can be very long, so keep the start of each section a trip plan needs.
    intro, *parts = re.split(r"^== ([^=]+) ==$", extract, flags=re.MULTILINE)
    sections = [f"Source: {pages[0].get('fullurl', '')}", intro[:2000]]
    for heading, text in zip(parts[::2], parts[1::2]):
        heading = heading.strip()
        if heading in {"Districts", "See", "Do", "Eat", "Sleep"}:
            sections.append(f"{heading}\n{text[:5000]}")
    return "\n\n".join(sections)


def build_agents(provider: str, api_key: str | None = None) -> tuple[Agent, Agent]:
    """Return a researcher with a search tool and a planner without one."""
    if provider == "OpenAI":
        model_id = os.getenv("OPENAI_MODEL", "").strip() or "gpt-6-luna"
        # OpenAI runs this search itself, so no separate search API key is needed.
        search = {"type": "web_search"}
        research_model = OpenAIResponses(id=model_id, api_key=api_key, timeout=120, max_tool_calls=5)
        planner_model = OpenAIResponses(id=model_id, api_key=api_key, timeout=120)
    else:
        model_id = os.getenv("OLLAMA_MODEL", "").strip() or "qwen3.5"
        search = search_wikivoyage
        research_model = Ollama(id=model_id, timeout=600, options={"num_ctx": 16384})
        planner_model = Ollama(id=model_id, timeout=600, options={"num_ctx": 16384})

    researcher = Agent(
        name="Researcher",
        model=research_model,
        tools=[search],
        tool_call_limit=5,
        instructions=[
            "Use your search tool to find sights, food and areas to stay that fit the trip.",
            "Return short notes. Link the source of every place you mention.",
        ],
        add_datetime_to_context=True,
    )
    planner = Agent(
        name="Planner",
        model=planner_model,
        instructions=[
            "Plan the trip using only places from the research notes.",
            "Return exactly one entry per day, in order. Keep each day's stops close together.",
        ],
        output_schema=Itinerary,
    )
    return researcher, planner


def run(agent: Agent, prompt: str):
    """Agno reports model and tool errors in the result, so raise them here."""
    result = agent.run(prompt)
    for tool in result.tools or []:
        if tool.tool_call_error:
            raise RuntimeError(f"{agent.name} search failed: {tool.result}")
    if result.status != RunStatus.completed or not result.content:
        raise RuntimeError(f"{agent.name} failed: {result.content or 'empty response'}")
    return result.content


def plan_trip(
    researcher: Agent, planner: Agent, destination: str, num_days: int, start: date, interests: str = ""
) -> tuple[str, Itinerary]:
    trip = f"Destination: {destination}\nStart date: {start}\nDays: {num_days}\nInterests: {interests.strip() or 'any'}"
    research = run(researcher, trip)
    plan = run(planner, f"{trip}\n\nResearch notes:\n{research}")
    if not isinstance(plan, Itinerary):
        raise RuntimeError("The planner did not return a valid itinerary. Try again.")
    if len(plan.days) != num_days:
        raise RuntimeError(f"Asked for {num_days} days but the planner returned {len(plan.days)}. Try again.")
    return research, plan


def to_ics(plan: Itinerary, start: date) -> bytes:
    """Create one all-day event per itinerary day."""
    calendar = Calendar()
    calendar.add("prodid", "-//AI Travel Agent//EN")
    calendar.add("version", "2.0")
    for offset, day in enumerate(plan.days):
        current = start + timedelta(days=offset)
        event = Event()
        event.add("uid", f"{current}-day-{offset + 1}@ai-travel-agent")
        event.add("dtstamp", datetime.now(timezone.utc))
        event.add("dtstart", current)
        event.add("dtend", current + timedelta(days=1))  # DTEND is exclusive in iCalendar.
        event.add("summary", f"Day {offset + 1}: {day.title}")
        event.add(
            "description",
            f"Morning: {day.morning}\n\nAfternoon: {day.afternoon}\n\nEvening: {day.evening}",
        )
        calendar.add_component(event)
    return calendar.to_ical()
