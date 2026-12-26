"""Exercise plan generation and persistence with offline research-agent outputs."""

import asyncio
import importlib
import json
import sys
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from models.travel_plan import TravelPlanAgentRequest, TravelPlanRequest, TravelPlanTeamResponse
from models.trip_db import Base, TripPlanOutput
from repository import trip_plan_repository as repository
from services import db_service


class TripPlanReplacementTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.engine = create_async_engine(
            f"sqlite+aiosqlite:///{Path(self.directory.name) / 'plans.sqlite'}"
        )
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

    async def test_the_four_research_agents_run_together(self):
        research = ["destination", "flight", "hotel", "food"]
        started = []
        all_started = asyncio.Event()

        def research_run(name):
            async def arun(prompt):
                started.append(name)
                if len(started) == len(research):
                    all_started.set()
                # Run one after another, the first agent would wait here for the others.
                await asyncio.wait_for(all_started.wait(), timeout=2)
                return SimpleNamespace(
                    messages=[SimpleNamespace(content=f"Offline {name} research")]
                )
            return arun

        for name in research:
            self.agents[name].arun.side_effect = research_run(name)

        await self.service.generate_travel_plan(self.request)

        # The itinerary agent reads the research, so it still gets all four results.
        itinerary_prompt = self.agents["itinerary"].arun.await_args.args[0]
        for name in research:
            self.assertIn(f"Offline {name} research", itinerary_prompt)
        self.assertIn(
            "Offline itinerary research", self.agents["budget"].arun.await_args.args[0]
        )


if __name__ == "__main__":
    unittest.main()
