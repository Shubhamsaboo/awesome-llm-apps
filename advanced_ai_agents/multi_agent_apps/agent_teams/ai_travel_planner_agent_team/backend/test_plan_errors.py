"""A failed research agent must leave its own message, not the TaskGroup wrapper."""

import asyncio
import io
import sys
import unittest
from types import ModuleType
from unittest.mock import AsyncMock, patch

from loguru import logger

from config.logger import configure_logger
from models.plan_task import TaskStatus
from models.travel_plan import TravelPlanAgentRequest, TravelPlanRequest
from services.errors import describe_error
import test_trip_plan_replacement as saved_plans


class DescribeErrorTests(unittest.TestCase):
    def test_messages(self):
        group = ExceptionGroup("outer", [
            ValueError("first"),
            ExceptionGroup("inner", [KeyError("second")]),
            ValueError("first"),
        ])
        for error, expected in [
            (ValueError("plain"), "plain"),
            (TimeoutError(), "TimeoutError"),
            (group, "first; 'second'"),
        ]:
            with self.subTest(expected=expected):
                self.assertEqual(describe_error(error), expected)


class ResearchFailureTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = saved_plans.TripPlanReplacementTests.asyncSetUp
    asyncTearDown = saved_plans.TripPlanReplacementTests.asyncTearDown

    async def test_status_and_log_hold_the_agent_error(self):
        self.agents["flight"].arun.side_effect = RuntimeError("insufficient credits")
        output = io.StringIO()
        with patch.object(self.service, "logger", logger):
            sink = logger.add(output, level="ERROR", diagnose=False)
            try:
                with self.assertRaises(ExceptionGroup):
                    await self.service.generate_travel_plan(self.request)
            finally:
                logger.remove(sink)
        status = await saved_plans.repository.get_trip_plan_status(self.request.trip_plan_id)
        self.assertEqual((status.status, status.error), ("failed", "insufficient credits"))
        self.assertIn("trip-to-replace: insufficient credits", output.getvalue())
        self.assertIn("Traceback", output.getvalue())


class RouterFailureTests(unittest.IsolatedAsyncioTestCase):
    async def test_task_row_holds_the_agent_error(self):
        service = ModuleType("services.plan_service")
        service.generate_travel_plan = AsyncMock(
            side_effect=ExceptionGroup("wrapper", [RuntimeError("x" * 600)])
        )
        self.addCleanup(sys.modules.pop, "router.plan", None)
        with patch.dict(sys.modules, {"services.plan_service": service}):
            from router import plan
        update = AsyncMock()
        request = TravelPlanAgentRequest(
            trip_plan_id="trip", travel_plan=TravelPlanRequest(destination="Paris", duration=2)
        )
        with patch.object(plan, "create_plan_task", AsyncMock()), \
                patch.object(plan, "update_task_status", update):
            await plan.trigger_trip_craft_agent(request)
            await asyncio.gather(*(job for _, job in plan._active_plans.values()))
        self.assertEqual(update.await_args.args[1], TaskStatus.error)
        self.assertEqual(update.await_args.kwargs["error_message"], "x" * 500)


class ConsoleLogTests(unittest.TestCase):
    def test_tracebacks_do_not_print_variable_values(self):
        output = io.StringIO()
        self.addCleanup(logger.remove)
        with patch("sys.stderr", output):
            configure_logger()
        # Joined here because a traceback prints this source line.
        api_key = "-".join(["secret", "value"])
        try:
            len(api_key) / 0
        except ZeroDivisionError as error:
            logger.opt(exception=error).error("failed")
        self.assertIn("ZeroDivisionError", output.getvalue())
        self.assertNotIn("secret-value", output.getvalue())


if __name__ == "__main__":
    unittest.main()
