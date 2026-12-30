"""Concurrent triggers and retries for one trip must not overwrite each other.

The router, generation service, repositories and a temporary SQLite database
are real. Only the research agents and the model conversion are offline.
"""

import asyncio
import importlib
import json
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from datetime import datetime

from sqlalchemy import event, select
from sqlalchemy.dialects import postgresql

from models import plan_task
from models.plan_task import PlanTask, TaskStatus
from models.trip_db import TripPlanOutput, TripPlanStatus
from repository import plan_task_repository as tasks
from services import db_service
from services.errors import SupersededAttempt
import test_trip_plan_replacement as saved_plans

repository = saved_plans.repository
TRIP = "trip-to-replace"


def reply(text):
    return SimpleNamespace(messages=[SimpleNamespace(content=text)])


class AttemptTestCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await saved_plans.TripPlanReplacementTests.asyncSetUp(self)
        async with self.engine.begin() as connection:
            await connection.run_sync(plan_task.Base.metadata.create_all)

    asyncTearDown = saved_plans.TripPlanReplacementTests.asyncTearDown

    async def new_task(self, trip_id=TRIP):
        return (await tasks.create_plan_task(trip_id, "travel_plan_generation", {})).id

    async def task_rows(self):
        async with db_service.get_db_session() as session:
            rows = (await session.execute(select(PlanTask).order_by(PlanTask.id))).scalars().all()
        return [(row.status, row.error_message) for row in rows]

    async def outputs(self, trip_id=TRIP):
        async with db_service.get_db_session() as session:
            rows = (await session.execute(
                select(TripPlanOutput).where(TripPlanOutput.tripPlanId == trip_id)
            )).scalars().all()
        return [row.itinerary for row in rows]


class StaleAttemptWriteTests(AttemptTestCase):
    """The repository refuses writes from an attempt that a newer one replaced."""

    async def newer_attempt_finishes(self):
        """What a newer attempt (for example in another worker) leaves behind."""
        newer = await self.new_task()
        await repository.create_trip_plan_output(
            TRIP, "Newer itinerary", "", replace_existing=True, attempt_id=newer)
        await repository.update_trip_plan_status(TRIP, "completed", attempt_id=newer)
        return newer

    async def test_stale_failure_cannot_mark_a_successful_retry_failed(self):
        stale = await self.new_task()

        async def fail_after_the_retry_succeeded(prompt):
            await self.newer_attempt_finishes()
            raise RuntimeError("old attempt ran out of credits")

        self.agents["flight"].arun.side_effect = fail_after_the_retry_succeeded
        with self.assertRaises(SupersededAttempt):
            await self.service.generate_travel_plan(self.request, attempt_id=stale)

        status = await repository.get_trip_plan_status(TRIP)
        self.assertEqual((status.status, status.error), ("completed", None))
        self.assertEqual(await self.outputs(), ["Newer itinerary"])

    async def test_stale_success_cannot_overwrite_the_newer_itinerary(self):
        stale = await self.new_task()

        async def finish_after_the_retry_succeeded(prompt):
            await self.newer_attempt_finishes()
            return reply("Stale budget")

        # The budget agent is the last research step before the itinerary is saved.
        self.agents["budget"].arun.side_effect = finish_after_the_retry_succeeded
        with self.assertRaises(SupersededAttempt):
            await self.service.generate_travel_plan(self.request, attempt_id=stale)

        status = await repository.get_trip_plan_status(TRIP)
        self.assertEqual((status.status, status.currentStep),
                         ("completed", "Queued for planning"))
        self.assertEqual(await self.outputs(), ["Newer itinerary"])
        self.assertEqual(self.service.convert_to_model.await_count, 0)

    async def test_every_guarded_write_rejects_a_stale_attempt(self):
        stale = await self.new_task()
        await self.newer_attempt_finishes()
        for write in (
            lambda: repository.create_trip_plan_status(TRIP, attempt_id=stale),
            lambda: repository.update_trip_plan_status(TRIP, "failed", error="x", attempt_id=stale),
            lambda: repository.create_trip_plan_output(TRIP, "Stale", attempt_id=stale),
            lambda: repository.create_trip_plan_output(
                TRIP, "Stale", replace_existing=True, attempt_id=stale),
        ):
            with self.assertRaisesRegex(SupersededAttempt, "superseded by attempt"):
                await write()
        status = await repository.get_trip_plan_status(TRIP)
        self.assertEqual((status.status, status.error), ("completed", None))
        self.assertEqual(await self.outputs(), ["Newer itinerary"])

    async def test_newest_attempt_and_unnumbered_callers_can_write(self):
        await self.new_task()
        newest = await self.new_task()
        # A newer attempt for another trip does not make this trip's attempt stale.
        await self.new_task("other-trip")
        updated = await repository.update_trip_plan_status(TRIP, "processing", attempt_id=newest)
        self.assertEqual(updated.status, "processing")
        await repository.create_trip_plan_output(TRIP, "Newest", attempt_id=newest)
        await repository.create_trip_plan_output(TRIP, "Unnumbered", replace_existing=True)
        updated = await repository.update_trip_plan_status(TRIP, "completed")
        self.assertEqual(updated.status, "completed")
        self.assertEqual(await self.outputs(), ["Unnumbered"])

    async def test_attempt_without_any_task_row_can_write(self):
        # Rows written before plan tasks existed, or a pruned task table.
        result = await self.service.generate_travel_plan(self.request, attempt_id=7)
        self.assertEqual(await self.outputs(), [result])


class AttemptAcceptanceTests(AttemptTestCase):
    """Accepting a trigger takes ownership of the trip in one transaction."""

    async def status_rows(self, trip_id=TRIP):
        async with db_service.get_db_session() as session:
            return (await session.execute(
                select(TripPlanStatus).where(TripPlanStatus.tripPlanId == trip_id)
            )).scalars().all()

    async def test_first_attempt_creates_the_status_row(self):
        self.assertEqual(await self.status_rows(), [])
        await self.new_task()
        row, = await self.status_rows()
        self.assertEqual((row.status, row.currentStep, row.error, row.completedAt),
                         ("processing", "Queued for planning", None, None))

    async def test_retry_clears_the_previous_error_and_completion(self):
        first = await self.new_task()
        finished = datetime(2026, 1, 2, 3, 4, 5)
        await repository.update_trip_plan_status(
            TRIP, "failed", current_step="Optimizing the budget", error="insufficient credits",
            started_at=finished, completed_at=finished, attempt_id=first)
        await repository.create_trip_plan_output(TRIP, "Earlier itinerary", attempt_id=first)

        await self.new_task()

        row, = await self.status_rows()
        self.assertEqual(
            (row.status, row.currentStep, row.error, row.startedAt, row.completedAt),
            ("processing", "Queued for planning", None, None, None))
        self.assertGreater(row.updatedAt, finished)
        # The saved itinerary stays readable until the retry replaces it.
        self.assertEqual(await self.outputs(), ["Earlier itinerary"])

    async def test_accepting_an_attempt_leaves_other_trips_alone(self):
        other = await self.new_task("other-trip")
        await repository.update_trip_plan_status(
            "other-trip", "failed", error="insufficient credits", attempt_id=other)
        await self.new_task()
        row, = await self.status_rows("other-trip")
        self.assertEqual((row.status, row.error), ("failed", "insufficient credits"))

    async def test_simultaneous_acceptance_gives_distinct_attempts_and_one_status_row(self):
        for _ in range(5):
            ids = await asyncio.gather(*(self.new_task() for _ in range(8)))
            self.assertEqual(len(set(ids)), 8)
        self.assertEqual(len(await self.status_rows()), 1)
        self.assertEqual(len(await self.task_rows()), 40)

    async def test_failed_acceptance_leaves_no_task_and_no_status_change(self):
        first = await self.new_task()
        await repository.update_trip_plan_status(
            TRIP, "failed", error="insufficient credits", attempt_id=first)
        with self.assertRaises(Exception):
            # The task type column holds 50 characters; SQLite needs a real violation.
            await tasks.create_plan_task(TRIP, "travel_plan_generation", object())
        row, = await self.status_rows()
        self.assertEqual((row.status, row.error), ("failed", "insufficient credits"))
        self.assertEqual(len(await self.task_rows()), 1)
        # The older attempt still owns the trip.
        await repository.update_trip_plan_status(TRIP, "processing", attempt_id=first)

    async def statements(self, call):
        """The statements a repository call runs, as PostgreSQL would receive them."""
        seen = []

        def record(connection, clause, multiparams, params, execution_options):
            if not isinstance(clause, str):
                seen.append(" ".join(str(clause.compile(dialect=postgresql.dialect())).split()))

        event.listen(self.engine.sync_engine, "before_execute", record)
        try:
            try:
                await call()
            except SupersededAttempt:
                pass
        finally:
            event.remove(self.engine.sync_engine, "before_execute", record)
        return seen

    def assert_locks_come_first(self, statements, then):
        """The trip row and the status row are locked before anything else runs."""
        self.assertRegex(statements[0], r"^SELECT trip_plan\.id FROM trip_plan WHERE .* FOR NO KEY UPDATE$")
        self.assertRegex(statements[1], r"FROM trip_plan_status WHERE .* FOR UPDATE$")
        self.assertRegex(statements[2], then)
        for statement in statements[2:]:
            self.assertNotIn("FOR ", statement)

    async def test_acceptance_locks_the_trip_before_inserting_the_task(self):
        for label in ("first attempt", "retry"):
            with self.subTest(label):
                statements = await self.statements(self.new_task)
                self.assert_locks_come_first(statements, "^INSERT INTO plan_tasks ")
                self.assertTrue(any("trip_plan_status" in s and s.startswith(("INSERT", "UPDATE"))
                                    for s in statements[3:]), statements)

    async def test_every_guarded_write_locks_the_trip_before_checking_the_attempt(self):
        current = await self.new_task()
        newest_task = r"^SELECT max\(plan_tasks\.id\) AS max_1 FROM plan_tasks WHERE"
        writes = {
            "status": lambda attempt: repository.update_trip_plan_status(
                TRIP, "processing", attempt_id=attempt),
            "new status": lambda attempt: repository.create_trip_plan_status(
                "trip-without-status", attempt_id=attempt),
            "itinerary": lambda attempt: repository.create_trip_plan_output(
                TRIP, "Itinerary", replace_existing=True, attempt_id=attempt),
        }
        for label, write in writes.items():
            with self.subTest(label, owner="current"):
                statements = await self.statements(lambda: write(current))
                self.assert_locks_come_first(statements, newest_task)
                self.assertTrue(any(s.startswith(("INSERT", "UPDATE")) for s in statements[3:]),
                                statements)
        await self.new_task()
        await self.new_task("trip-without-status")
        for label, write in writes.items():
            with self.subTest(label, owner="stale"):
                statements = await self.statements(lambda: write(0))
                self.assert_locks_come_first(statements, newest_task)
                self.assertEqual(len(statements), 3, statements)

    async def test_unnumbered_write_takes_no_lock(self):
        await self.new_task()
        statements = await self.statements(
            lambda: repository.update_trip_plan_status(TRIP, "processing"))
        self.assertFalse([s for s in statements if "FOR " in s or "plan_tasks" in s], statements)

    async def paused_write(self, attempt, status, pause):
        """A guarded status write that waits, lock held, between its check and its commit."""
        checked = asyncio.Event()
        check = repository._require_current_attempt

        async def check_then_wait(session, trip_plan_id, attempt_id):
            await check(session, trip_plan_id, attempt_id)
            checked.set()
            await pause.wait()

        with patch.object(repository, "_require_current_attempt", check_then_wait):
            write = asyncio.create_task(repository.update_trip_plan_status(
                TRIP, status, error="old attempt ran out of credits", attempt_id=attempt))
            await checked.wait()
        return write

    async def test_attempt_accepted_during_an_older_write_waits_and_then_owns_the_trip(self):
        older = await self.new_task()
        pause = asyncio.Event()
        write = await self.paused_write(older, "failed", pause)

        accept = asyncio.create_task(self.new_task())
        await asyncio.sleep(0.2)
        # The older write passed its check, so the new attempt must wait for it.
        self.assertFalse(accept.done())

        pause.set()
        await write
        newer = await accept
        self.assertGreater(newer, older)
        row, = await self.status_rows()
        self.assertEqual((row.status, row.error), ("processing", None))
        with self.assertRaises(SupersededAttempt):
            await repository.update_trip_plan_status(TRIP, "failed", attempt_id=older)

    async def test_older_write_that_starts_after_acceptance_is_refused(self):
        older = await self.new_task()
        await self.new_task()
        pause = asyncio.Event()
        pause.set()
        with patch.object(repository, "_require_current_attempt",
                          wraps=repository._require_current_attempt) as check:
            with self.assertRaises(SupersededAttempt):
                await repository.update_trip_plan_status(
                    TRIP, "failed", error="old attempt ran out of credits", attempt_id=older)
        check.assert_awaited_once()
        row, = await self.status_rows()
        self.assertEqual((row.status, row.error), ("processing", None))


class ConcurrentTriggerTests(AttemptTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.addCleanup(sys.modules.pop, "router.plan", None)
        sys.modules.pop("router.plan", None)
        self.plan = importlib.import_module("router.plan")
        self.patches.enter_context(patch.object(self.plan, "logger"))
        self.running = 0
        self.most_running = 0
        self.started = []
        self.release = {}
        self.agents["destination"].arun.side_effect = self.research

    async def research(self, prompt):
        """The first research step: records overlap and can hold an attempt open."""
        attempt = len(self.started) + 1
        self.started.append(attempt)
        self.running += 1
        self.most_running = max(self.most_running, self.running)
        try:
            if attempt in self.release:
                await self.release[attempt].wait()
            return reply(f"Destination research from attempt {attempt}")
        finally:
            self.running -= 1

    def hold(self, attempt):
        self.release[attempt] = asyncio.Event()

    async def trigger(self):
        response = await self.plan.trigger_trip_craft_agent(self.request)
        self.assertTrue(response.success)
        return self.plan._active_plans[TRIP][1]

    async def until_started(self, count):
        async with asyncio.timeout(5):
            while len(self.started) < count:
                await asyncio.sleep(0)

    async def settle(self, *jobs):
        async with asyncio.timeout(20):
            await asyncio.gather(*jobs, return_exceptions=True)
            while self.plan._bookkeeping:
                await asyncio.gather(*self.plan._bookkeeping, return_exceptions=True)

    async def saved_destination(self):
        itinerary, = await self.outputs()
        return json.loads(itinerary)["destination_agent_response"]

    async def test_retry_supersedes_the_running_attempt(self):
        self.hold(1)
        first = await self.trigger()
        await self.until_started(1)
        second = await self.trigger()
        await self.settle(first, second)

        self.assertTrue(first.cancelled())
        self.assertEqual(self.most_running, 1)
        self.assertEqual(await self.saved_destination(), "Destination research from attempt 2")
        status = await repository.get_trip_plan_status(TRIP)
        self.assertEqual((status.status, status.error), ("completed", None))
        self.assertEqual(await self.task_rows(), [
            (TaskStatus.error, "Cancelled: superseded by a newer attempt"),
            (TaskStatus.success, None),
        ])
        self.assertEqual(self.plan._active_plans, {})

    async def test_burst_of_triggers_runs_one_attempt_at_a_time_and_keeps_the_last(self):
        self.hold(1)
        jobs = [await self.trigger()]
        await self.until_started(1)
        jobs.append(await self.trigger())
        jobs.append(await self.trigger())
        jobs.append(await self.trigger())
        await self.settle(*jobs)

        self.assertEqual(self.most_running, 1)
        # Research starts are numbered in order. A replaced trigger usually
        # stops before it starts research, but it may start and then be
        # cancelled if the next trigger is still being accepted, so between
        # two and four starts are legitimate. The plan kept is the last one.
        self.assertEqual(self.started, list(range(1, len(self.started) + 1)))
        self.assertIn(len(self.started), (2, 3, 4))
        self.assertEqual(await self.saved_destination(),
                         f"Destination research from attempt {len(self.started)}")
        rows = await self.task_rows()
        outcomes = [row[0] for row in rows]
        # The held first attempt can only end by being replaced and the last
        # one must finish. The two in between are normally replaced, but one
        # that runs to the end before the next trigger is accepted finished
        # legitimately; none may be left unfinished.
        self.assertEqual((outcomes[0], outcomes[-1]), (TaskStatus.error, TaskStatus.success))
        self.assertLessEqual(set(outcomes[1:3]), {TaskStatus.error, TaskStatus.success})
        self.assertEqual((await repository.get_trip_plan_status(TRIP)).status, "completed")

    async def test_cancelled_read_does_not_block_the_task_outcome(self):
        task_id = await self.new_task()

        async def interrupted_job():
            loop = asyncio.get_running_loop()
            job = asyncio.current_task()

            # Cancel on the SQLite worker before the row reaches the event loop.
            def cancel_reader():
                loop.call_soon_threadsafe(job.cancel)

            try:
                async with self.engine.connect() as connection:
                    raw = await connection.get_raw_connection()
                    await raw.driver_connection.create_function("cancel_reader", 0, cancel_reader)
                    await connection.exec_driver_sql("SELECT cancel_reader() FROM plan_tasks")
            except asyncio.CancelledError:
                await tasks.update_task_status(task_id, TaskStatus.error, error_message="Cancelled")
                raise

        with self.assertRaises(asyncio.CancelledError):
            await asyncio.create_task(interrupted_job())
        self.assertEqual(await self.task_rows(), [(TaskStatus.error, "Cancelled")])

    async def test_simultaneous_triggers_leave_one_complete_plan(self):
        responses = await asyncio.gather(
            *(self.plan.trigger_trip_craft_agent(self.request) for _ in range(5)))
        self.assertEqual([response.success for response in responses], [True] * 5)
        async with asyncio.timeout(20):
            while self.plan._active_plans:
                await asyncio.sleep(0.01)
        await self.settle()

        # However the five requests interleave, attempts never overlap, every
        # attempt reaches a final state and the newest one produced the plan.
        self.assertEqual(self.most_running, 1)
        rows = await self.task_rows()
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[-1], (TaskStatus.success, None))
        for status, message in rows[:-1]:
            if status is not TaskStatus.success:
                self.assertEqual(status, TaskStatus.error)
                self.assertIn("uperseded", message)
        self.assertEqual(await self.saved_destination(),
                         f"Destination research from attempt {self.started[-1]}")
        status = await repository.get_trip_plan_status(TRIP)
        self.assertEqual((status.status, status.error), ("completed", None))

    async def test_failed_older_attempt_cannot_fail_the_running_retry(self):
        self.hold(1)
        self.hold(2)
        first = await self.trigger()
        await self.until_started(1)
        second = await self.trigger()
        await self.until_started(2)
        # The older attempt is already stopped while the retry is still researching.
        self.assertTrue(first.done())
        status = await repository.get_trip_plan_status(TRIP)
        self.assertEqual((status.status, status.error), ("processing", None))
        self.release[2].set()
        await self.settle(first, second)
        status = await repository.get_trip_plan_status(TRIP)
        self.assertEqual((status.status, status.error), ("completed", None))

    async def test_late_registration_of_an_older_trigger_does_not_replace_the_newer(self):
        older, newer = await self.new_task(), await self.new_task()
        self.hold(1)
        newer_job = self.plan._start_plan_job(self.request, newer)
        await self.until_started(1)
        older_job = self.plan._start_plan_job(self.request, older)
        self.assertIs(self.plan._active_plans[TRIP][1], newer_job)
        self.release[1].set()
        await self.settle(newer_job, older_job)

        self.assertEqual(self.started, [1])
        self.assertEqual(await self.task_rows(), [
            (TaskStatus.error, "Superseded by a newer attempt"),
            (TaskStatus.success, None),
        ])
        self.assertEqual((await repository.get_trip_plan_status(TRIP)).status, "completed")

    async def test_older_trigger_arriving_after_the_newer_finished_changes_nothing(self):
        older, newer = await self.new_task(), await self.new_task()
        await self.settle(self.plan._start_plan_job(self.request, newer))
        saved = await self.outputs()
        await self.settle(self.plan._start_plan_job(self.request, older))

        self.assertEqual(self.started, [1])
        self.assertEqual(await self.outputs(), saved)
        self.assertEqual(await self.task_rows(), [
            (TaskStatus.error, "Superseded by a newer attempt"),
            (TaskStatus.success, None),
        ])
        self.assertEqual((await repository.get_trip_plan_status(TRIP)).status, "completed")

    async def test_attempt_that_ignores_cancellation_does_not_block_or_undo_the_retry(self):
        stubborn = asyncio.Event()

        async def ignore_cancellation(prompt):
            self.started.append(len(self.started) + 1)
            if len(self.started) > 1:
                return reply("Destination research from the retry")
            while not stubborn.is_set():
                try:
                    await stubborn.wait()
                except asyncio.CancelledError:
                    pass
            return reply("Destination research from the stubborn attempt")

        self.agents["destination"].arun.side_effect = ignore_cancellation
        with patch.object(self.plan, "SUPERSEDE_TIMEOUT_SECONDS", 0.05):
            first = await self.trigger()
            await self.until_started(1)
            second = await self.trigger()
            async with asyncio.timeout(5):
                await second
        self.assertFalse(first.done())
        self.assertEqual(await self.saved_destination(), "Destination research from the retry")

        stubborn.set()
        await self.settle(first)
        self.assertEqual(await self.saved_destination(), "Destination research from the retry")
        status = await repository.get_trip_plan_status(TRIP)
        self.assertEqual((status.status, status.error), ("completed", None))
        rows = await self.task_rows()
        self.assertEqual(rows[1], (TaskStatus.success, None))
        self.assertEqual(rows[0][0], TaskStatus.error)
        self.assertIn("uperseded", rows[0][1])

    async def test_retry_during_the_outcome_write_still_records_the_outcome(self):
        """A job cancelled while it writes its final row must not stay in progress."""
        for failure, message in (
            (RuntimeError("insufficient credits"), "insufficient credits"),
            (None, None),
        ):
            with self.subTest(failure=failure):
                self.agents["flight"].arun.side_effect = failure
                writing, release = asyncio.Event(), asyncio.Event()
                update = self.plan.update_task_status

                async def slow_final_write(task_id, status, **fields):
                    if status is not TaskStatus.in_progress and not release.is_set():
                        writing.set()
                        await release.wait()
                    return await update(task_id, status, **fields)

                before = len(await self.task_rows())
                with patch.object(self.plan, "update_task_status", slow_final_write):
                    first = await self.trigger()
                    await writing.wait()
                    self.agents["flight"].arun.side_effect = None
                    second = await self.trigger()
                    await asyncio.sleep(0.05)   # the retry has cancelled the first job
                    release.set()
                    await self.settle(first, second)
                rows = (await self.task_rows())[before:]
                expected = (TaskStatus.success, None) if failure is None else (TaskStatus.error, message)
                self.assertEqual(rows, [expected, (TaskStatus.success, None)])
                self.assertEqual((await repository.get_trip_plan_status(TRIP)).status, "completed")

    async def test_retry_after_a_failed_attempt_completes(self):
        self.agents["flight"].arun.side_effect = RuntimeError("insufficient credits")
        await self.settle(await self.trigger())
        status = await repository.get_trip_plan_status(TRIP)
        self.assertEqual((status.status, status.error), ("failed", "insufficient credits"))

        self.agents["flight"].arun.side_effect = None
        await self.settle(await self.trigger())
        self.assertEqual((await repository.get_trip_plan_status(TRIP)).status, "completed")
        self.assertEqual(await self.task_rows(), [
            (TaskStatus.error, "insufficient credits"),
            (TaskStatus.success, None),
        ])

    async def test_other_trips_keep_running(self):
        self.hold(1)
        first = await self.trigger()
        await self.until_started(1)
        other = self.request.model_copy(update={"trip_plan_id": "other-trip"})
        await self.plan.trigger_trip_craft_agent(other)
        other_job = self.plan._active_plans["other-trip"][1]
        await self.settle(other_job)
        self.assertFalse(first.done())
        self.assertEqual(len(await self.outputs("other-trip")), 1)
        self.release[1].set()
        await self.settle(first)
        self.assertEqual(await self.saved_destination(), "Destination research from attempt 1")


if __name__ == "__main__":
    unittest.main()
