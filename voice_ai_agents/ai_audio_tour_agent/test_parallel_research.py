import asyncio
from contextlib import nullcontext
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import manager


class ParallelResearchTests(unittest.IsolatedAsyncioTestCase):
    def make_manager(self):
        tour = manager.TourManager()
        tour.printer = MagicMock()
        tour._get_plan = AsyncMock()
        tour._get_culinary = AsyncMock()
        tour._get_culture = AsyncMock()
        tour._get_final_tour = AsyncMock(return_value=SimpleNamespace(
            introduction="Welcome", architecture="Architecture", history="History",
            culture="Culture", culinary="Culinary", conclusion="Goodbye",
        ))
        return tour

    async def test_specialists_start_together_and_keep_their_results(self):
        tour = self.make_manager()
        started = set()
        both_started = asyncio.Event()

        async def research(name, query, interests, word_limit):
            self.assertEqual(word_limit, 375)
            started.add(name)
            if len(started) == 2:
                both_started.set()
            await both_started.wait()
            return SimpleNamespace(output=name)

        tour._get_architecture = lambda *args: research("architecture", *args)
        tour._get_history = lambda *args: research("history", *args)
        with patch.object(manager, "trace", return_value=nullcontext()):
            result = await asyncio.wait_for(tour.run("Rome", ["Architecture", "History"], "5"), 1)

        self.assertEqual(result, "Welcome\n\nArchitecture\n\nHistory\n\nGoodbye")
        collected = tour._get_final_tour.call_args.args[3]
        self.assertEqual({key: value.output for key, value in collected.items()},
                         {"architecture": "architecture", "history": "history"})
        tour._get_culinary.assert_not_called()
        tour._get_culture.assert_not_called()

    async def test_failed_specialist_cancels_and_awaits_its_siblings(self):
        tour = self.make_manager()
        started, cancelled = asyncio.Event(), asyncio.Event()

        async def fail(*args):
            await started.wait()
            raise RuntimeError("research failed")

        async def pending(*args):
            started.set()
            try:
                await asyncio.Future()
            finally:
                cancelled.set()

        tour._get_architecture, tour._get_history = fail, pending
        with patch.object(manager, "trace", return_value=nullcontext()):
            with self.assertRaisesRegex(RuntimeError, "research failed"):
                await asyncio.wait_for(tour.run("Rome", ["Architecture", "History"], "5"), 1)
        self.assertTrue(cancelled.is_set())
        tour._get_final_tour.assert_not_called()

    async def test_final_script_keeps_bookends_and_only_selected_sections(self):
        for interests, expected in [
            (["Culture"], "Welcome\n\nCulture\n\nGoodbye"),
            (["Culinary", "History", "Architecture", "Culture"],
             "Welcome\n\nArchitecture\n\nHistory\n\nCulture\n\nCulinary\n\nGoodbye"),
        ]:
            with self.subTest(interests=interests):
                tour = self.make_manager()
                for name in ("architecture", "history", "culinary", "culture"):
                    setattr(tour, f"_get_{name}", AsyncMock(return_value=SimpleNamespace(output=name)))
                with patch.object(manager, "trace", return_value=nullcontext()):
                    script = await tour.run("Rome", interests, "5")
                self.assertEqual(script, expected)


if __name__ == "__main__":
    unittest.main()
