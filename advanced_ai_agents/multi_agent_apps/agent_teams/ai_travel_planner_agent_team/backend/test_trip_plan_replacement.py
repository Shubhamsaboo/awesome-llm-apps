"""Exercise plan generation and persistence with offline research-agent outputs."""

import asyncio
import importlib
import json
import sys
import tempfile
import unittest
from contextlib import ExitStack, closing
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from sqlalchemy import event, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from models.travel_plan import TravelPlanAgentRequest, TravelPlanRequest, TravelPlanTeamResponse
from models.trip_db import Base, TripPlanOutput
from repository import trip_plan_repository as repository
from services import db_service


def sqlite_engine(path):
    """A SQLite engine whose concurrent transactions queue instead of failing.

    SQLite has no row locks, so SELECT ... FOR UPDATE is not rendered for it.
    Starting every transaction with BEGIN IMMEDIATE takes the database write
    lock up front, which gives the same one-at-a-time order the row locks give
    on PostgreSQL. Without it, two transactions that both read and then write
    fail with "database is locked" no matter how long the busy timeout is.
    """
    engine = create_async_engine(f"sqlite+aiosqlite:///{path}", connect_args={"timeout": 60})

    # A cancelled SELECT can keep its cursor alive after the connection is
    # discarded. Roll back its write lock before close, and let the next writer
    # commit while the old read cursor still exists.
    @event.listens_for(engine.sync_engine, "first_connect")
    def enable_wal(dbapi_connection, record):
        with closing(dbapi_connection.cursor()) as cursor:
            cursor.execute("PRAGMA journal_mode=WAL")

    @event.listens_for(engine.sync_engine, "invalidate")
    def rollback_cancelled_query(dbapi_connection, record, error):
        if isinstance(error, asyncio.CancelledError):
            dbapi_connection.rollback()

    @event.listens_for(engine.sync_engine, "connect")
    def leave_transactions_to_sqlalchemy(dbapi_connection, record):
        dbapi_connection.isolation_level = None

    @event.listens_for(engine.sync_engine, "begin")
    def take_the_write_lock(connection):
        connection.exec_driver_sql("BEGIN IMMEDIATE")

    return engine


class TripPlanReplacementTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.engine = sqlite_engine(Path(self.directory.name) / "plans.sqlite")
        async with self.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

        self.patches = ExitStack()
        self.patches.enter_context(patch.object(
            db_service, "_session_factory",
            async_sessionmaker(self.engine, expire_on_commit=False, autoflush=False),
        ))
        # Only the external research/model boundaries are replaced. The service,
        # request models, repository, session context and database are real.
        self.agents = {}
        modules = {}
        for module_name, attribute in [
            ("destination", "destination_agent"), ("flight", "flight_search_agent"),
            ("hotel", "hotel_search_agent"), ("food", "dining_agent"),
            ("itinerary", "itinerary_agent"), ("budget", "budget_agent"),
        ]:
            agent = SimpleNamespace(arun=AsyncMock(return_value=SimpleNamespace(
                messages=[SimpleNamespace(content=f"Offline {module_name} research")]
            )))
            self.agents[module_name] = agent
            module = ModuleType(f"agents.{module_name}")
            setattr(module, attribute, agent)
            modules[module.__name__] = module
        team = ModuleType("agents.team")
        team.trip_planning_team = None
        modules[team.__name__] = team
        structured = ModuleType("agents.structured_output")
        structured.convert_to_model = AsyncMock(return_value=TravelPlanTeamResponse(
            day_by_day_plan=[], hotels=[], attractions=[], flights=[], restaurants=[],
            budget_insights=["Offline budget"], tips=[],
        ).model_dump_json())
        modules[structured.__name__] = structured
        self.patches.enter_context(patch.dict(sys.modules, modules))
        self.service = importlib.import_module("services.plan_service")
        self.patches.enter_context(patch.object(self.service, "logger", Mock()))
        self.request = TravelPlanAgentRequest(
            trip_plan_id="trip-to-replace",
            travel_plan=TravelPlanRequest(destination="Paris", duration=2),
        )

    async def asyncTearDown(self):
        self.patches.close()
        await self.engine.dispose()
        self.directory.cleanup()

    async def seed(self, trip_id="trip-to-replace", itinerary="Previously saved itinerary"):
        return await repository.create_trip_plan_output(trip_id, itinerary, "Saved summary")

    async def test_failed_replacement_insert_keeps_the_saved_plan(self):
        previous = await self.seed()
        async with self.engine.begin() as connection:
            await connection.execute(text("""
                CREATE TRIGGER reject_replacement BEFORE INSERT ON trip_plan_output
                WHEN NEW.tripPlanId = 'trip-to-replace'
                BEGIN SELECT RAISE(ABORT, 'replacement storage unavailable'); END
            """))

        with self.assertRaises(IntegrityError):
            await self.service.generate_travel_plan(self.request)

        status = await repository.get_trip_plan_status(self.request.trip_plan_id)
        self.assertEqual(status.status, "failed")
        self.assertIn("replacement storage unavailable", status.error)
        saved = await repository.get_trip_plan_output(self.request.trip_plan_id)
        self.assertIsNotNone(saved)
        self.assertEqual((saved.id, saved.itinerary, saved.summary),
                         (previous.id, previous.itinerary, previous.summary))

    async def test_serialization_failure_keeps_the_saved_plan(self):
        previous = await self.seed()
        self.agents["budget"].arun.return_value.messages[-1].content = object()

        with self.assertRaises(TypeError):
            await self.service.generate_travel_plan(self.request)

        saved = await repository.get_trip_plan_output(self.request.trip_plan_id)
        self.assertIsNotNone(saved)
        self.assertEqual(saved.id, previous.id)
        self.assertEqual(saved.itinerary, previous.itinerary)
        status = await repository.get_trip_plan_status(self.request.trip_plan_id)
        self.assertEqual(status.status, "failed")

    async def test_success_replaces_all_old_outputs_and_leaves_other_trips_alone(self):
        old = [await self.seed(itinerary="Old version 1"),
               await self.seed(itinerary="Old version 2")]
        other = await self.seed("other-trip", "Another trip's itinerary")

        result = await self.service.generate_travel_plan(self.request)

        async with db_service.get_db_session() as session:
            outputs = (await session.execute(select(TripPlanOutput))).scalars().all()
        self.assertEqual(len(outputs), 2)
        saved = await repository.get_trip_plan_output(self.request.trip_plan_id)
        self.assertNotIn(saved.id, [entry.id for entry in old])
        self.assertEqual(saved.itinerary, result)
        self.assertEqual(saved.summary, "")
        self.assertEqual(json.loads(result)["budget_agent_response"], "Offline budget research")
        preserved = await repository.get_trip_plan_output("other-trip")
        self.assertEqual((preserved.id, preserved.itinerary), (other.id, other.itinerary))
        status = await repository.get_trip_plan_status(self.request.trip_plan_id)
        self.assertEqual(status.status, "completed")
        for agent in self.agents.values():
            agent.arun.assert_awaited_once()

    async def test_first_generation_creates_a_readable_output(self):
        result = await self.service.generate_travel_plan(self.request)
        saved = await repository.get_trip_plan_output(self.request.trip_plan_id)
        self.assertEqual(saved.itinerary, result)
        status = await repository.get_trip_plan_status(self.request.trip_plan_id)
        self.assertEqual(status.status, "completed")


if __name__ == "__main__":
    unittest.main()
