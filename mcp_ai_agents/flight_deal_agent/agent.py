"""Find a one-way fare within a budget using local intent parsing and hosted MCP."""

import asyncio
import os
from datetime import UTC, date, datetime, timedelta

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from pydantic import BaseModel, Field


class Trip(BaseModel, extra="forbid"):
    origin: str = Field(pattern="^[A-Z]{3}$")
    destination: str = Field(pattern="^[A-Z]{3}$")
    start: date
    end: date
    budget_usd: int = Field(ge=0, strict=True)


def plan(request: str) -> Trip:
    today = datetime.now(UTC).date()
    reply = httpx.post(
        "http://127.0.0.1:11434/api/chat",
        json={
            "model": os.getenv("OLLAMA_MODEL", "qwen2.5:3b"),
            "messages": [
                {
                    "role": "system",
                    "content": (
                        f"Today is {today}. Extract the one-way flight request using IATA codes, "
                        "inclusive YYYY-MM-DD dates and a whole USD budget. Use the same date "
                        "twice for a single day. Set the budget to 0 for unsupported or missing details."
                    ),
                },
                {"role": "user", "content": request},
            ],
            "format": Trip.model_json_schema(),
            "stream": False,
            "options": {"temperature": 0, "num_predict": 200},
        },
        timeout=60,
        trust_env=False,
    )
    reply.raise_for_status()
    trip = Trip.model_validate_json(reply.json()["message"]["content"])
    validate(trip, today)
    return trip


def validate(trip: Trip, today: date):
    if (
        not trip.budget_usd
        or trip.origin == trip.destination
        or not today <= trip.start <= trip.end <= today + timedelta(days=329)
        or (trip.end - trip.start).days > 30
    ):
        raise ValueError("Check route and dates")


async def find_deal(trip: Trip, session: ClientSession) -> str:
    async def call(tool, **dates):
        result = await session.call_tool(
            tool,
            {
                "origin": trip.origin,
                "destination": trip.destination,
                "market": "US",
                "max_price": trip.budget_usd,
                **dates,
            },
        )
        if result.isError or result.structuredContent is None:
            raise ValueError(f"{tool} returned no usable data")
        return result.structuredContent

    def lowest(rows):
        return min(
            (
                r
                for r in rows
                if r["price"]
                and r["price"]["currency"] == "USD"
                and 0 < r["price"]["amount"] <= trip.budget_usd
            ),
            key=lambda r: r["price"]["amount"],
            default=None,
        )

    calendar = await call(
        "search_cheapest_dates",
        departure_date_range={
            "start": trip.start.isoformat(),
            "end": trip.end.isoformat(),
        },
    )
    day = lowest(calendar["dates"])
    if day is None:
        return "No calendar quote within budget."
    departure = day["departure_date"]
    if not trip.start <= date.fromisoformat(departure) <= trip.end:
        raise ValueError("Date outside the approved window")
    fares = await call("search_flights", departure_date=departure)
    offer = lowest(fares["itineraries"])
    if offer is None:
        return f"No matching itinerary on {departure}. Other dates may still qualify."
    price = offer["price"]
    segments = offer["legs"][0]["segments"]
    route = " → ".join(
        [segments[0]["departure_airport"], *(s["arrival_airport"] for s in segments)]
    )
    return (
        f"{route} departing {segments[0]['departure_time_local']} local, "
        f"USD {price['amount']:.2f} ({price['status']}). Recheck before booking."
    )


async def main():
    key = os.getenv("IGNAV_API_KEY", "").strip()
    if not key:
        raise SystemExit("Set IGNAV_API_KEY in your local environment.")
    try:
        trip = plan(input("One-way trip for one adult, dates and USD budget? "))
    except httpx.HTTPError:
        raise SystemExit("Check your local Ollama server and model.") from None
    except (ValueError, KeyError, TypeError):
        raise SystemExit("Check the proposed route, date window and whole-dollar budget.") from None
    print(
        f"{trip.origin} → {trip.destination}, {trip.start} to {trip.end}, up to USD {trip.budget_usd}"
    )
    if input("Allow up to two metered searches? [y/N] ").strip().lower() != "y":
        return
    async with (
        asyncio.timeout(90),
        httpx.AsyncClient(headers={"X-Api-Key": key}, timeout=45, trust_env=False) as http,
        streamable_http_client("https://ignav.com/mcp", http_client=http) as (read, write, _),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        print(await find_deal(trip, session))


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (EOFError, KeyboardInterrupt):
        raise SystemExit("Cancelled.") from None
    except (ExceptionGroup, TimeoutError):
        raise SystemExit("Search failed. Check your Ignav key, route and connection.") from None
