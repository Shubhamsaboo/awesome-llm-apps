"""Synthetic tool responses. No API keys, network or local model required."""

from datetime import date
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

from mcp import ClientSession
from mcp.types import CallToolResult

from agent import Trip, find_deal, validate


def reply(**data):
    return CallToolResult(content=[], structuredContent=data)


class AgentTest(IsolatedAsyncioTestCase):
    trip = Trip(
        origin="SFO",
        destination="JFK",
        start=date(2030, 6, 1),
        end=date(2030, 6, 3),
        budget_usd=300,
    )

    def test_request_bounds(self):
        today = date(2030, 6, 1)
        validate(self.trip, today)
        for change in (
            {"budget_usd": 0},
            {"start": date(2030, 5, 31)},
            {"end": date(2030, 7, 2)},
            {"start": date(2031, 5, 1), "end": date(2031, 5, 2)},
            {"destination": "SFO"},
        ):
            with self.assertRaises(ValueError):
                validate(self.trip.model_copy(update=change), today)

    async def test_recheck_only_cheapest_usd_day(self):
        session = AsyncMock(spec=ClientSession)
        calendar = reply(
            dates=[
                {"price": None},
                {"departure_date": "2030-06-02", "price": {"currency": "USD", "amount": 270}},
                {"departure_date": "2030-06-03", "price": {"currency": "USD", "amount": 205}},
            ]
        )
        segments = [
            {"departure_airport": "SFO", "arrival_airport": "ORD", "departure_time_local": "2030-06-03T08:00"},
            {"departure_airport": "MDW", "arrival_airport": "JFK", "departure_time_local": "2030-06-03T20:00"},
        ]
        fares = reply(
            itineraries=[
                {
                    "price": {"amount": 227, "currency": "USD", "status": "unverified"},
                    "legs": [{"segments": segments}],
                }
            ]
        )
        session.call_tool.side_effect = [calendar, fares]
        output = await find_deal(self.trip, session)
        first, second = session.call_tool.await_args_list
        for call in (first, second):
            self.assertEqual(call.args[1]["market"], "US")
            self.assertEqual(call.args[1]["max_price"], 300)
        self.assertEqual(first.args[0], "search_cheapest_dates")
        self.assertEqual(second.args[0], "search_flights")
        self.assertEqual(second.args[1]["departure_date"], "2030-06-03")
        self.assertIn("SFO → ORD, MDW → JFK", output)
        self.assertIn("USD 227.00 (unverified)", output)

    async def test_mismatched_currency_stops_after_calendar(self):
        session = AsyncMock(spec=ClientSession)
        session.call_tool.return_value = reply(dates=[{"price": {"currency": "EUR", "amount": 1}}])
        self.assertIn("No calendar quote", await find_deal(self.trip, session))
        self.assertEqual(session.call_tool.await_count, 1)

    async def test_reject_unapproved_departure(self):
        session = AsyncMock(spec=ClientSession)
        session.call_tool.return_value = reply(
            dates=[
                {"departure_date": "2030-07-01", "price": {"currency": "USD", "amount": 55}},
            ]
        )
        with self.assertRaises(ValueError):
            await find_deal(self.trip, session)
        self.assertEqual(session.call_tool.await_count, 1)
