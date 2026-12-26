"""Check that only a caller holding the shared secret can start an agent run."""

import asyncio
import importlib
import os
import sys
import unittest
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import FastAPI

BODY = {"trip_plan_id": "trip-1", "travel_plan": {"destination": "Paris", "duration": 2}}


class TriggerSecretTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        # Only the agent run and the task table are replaced. The route is real.
        self.service = ModuleType("services.plan_service")
        self.service.generate_travel_plan = AsyncMock(return_value="{}")
        self.tasks = ModuleType("repository.plan_task_repository")
        self.tasks.create_plan_task = AsyncMock(return_value=SimpleNamespace(id="task-1"))
        self.tasks.update_task_status = AsyncMock()
        modules = patch.dict(sys.modules, {
            self.service.__name__: self.service, self.tasks.__name__: self.tasks,
        })
        modules.start()
        self.addCleanup(modules.stop)
        sys.modules.pop("router.plan", None)
        self.plan = importlib.import_module("router.plan")
        app = FastAPI()
        app.include_router(self.plan.router)
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://backend.test"
        )
        self.addAsyncCleanup(self.client.aclose)

    async def trigger(self, configured, headers):
        with patch.dict(os.environ):
            os.environ.pop("BACKEND_API_SECRET", None)
            if configured is not None:
                os.environ["BACKEND_API_SECRET"] = configured
            return await self.client.post("/api/plan/trigger", json=BODY, headers=headers)

    async def test_no_run_starts_without_the_configured_secret(self):
        for name, configured, headers, expected in [
            ("no secret configured, none sent", None, {}, 503),
            ("no secret configured, one sent", None, {"X-Backend-Secret": "guess"}, 503),
            ("empty secret configured, empty sent", "", {"X-Backend-Secret": ""}, 503),
            ("secret configured, none sent", "s3cret", {}, 401),
            ("secret configured, wrong one sent", "s3cret", {"X-Backend-Secret": "s3cre"}, 401),
        ]:
            with self.subTest(name):
                response = await self.trigger(configured, headers)
                self.assertEqual(response.status_code, expected)
        self.tasks.create_plan_task.assert_not_awaited()
        self.service.generate_travel_plan.assert_not_awaited()

    async def test_the_right_secret_starts_one_run_and_holds_its_task_until_done(self):
        release = asyncio.Event()

        async def run(request):
            await release.wait()
            return "{}"

        self.service.generate_travel_plan.side_effect = run
        response = await self.trigger("s3cret", {"X-Backend-Secret": "s3cret"})
        self.assertEqual(response.status_code, 200)
        (task,) = self.plan.background_tasks
        release.set()
        await task
        await asyncio.sleep(0)
        self.assertEqual(len(self.plan.background_tasks), 0)
        self.service.generate_travel_plan.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
