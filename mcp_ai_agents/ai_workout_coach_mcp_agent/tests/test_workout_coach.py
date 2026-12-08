"""Deterministic offline unit tests for the AI Workout Coach MCP Agent."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from typing import Any

import pytest

from agent import (
    audit_exercise_list,
    build_deterministic_plan,
    run_llm_coach,
    truncate_text,
)
from balance import PlannedExercise, analyze_balance, format_plan_markdown
from cli import build_parser
from mcp_client import extract_tool_payload


FAKE_CATALOG: dict[str, dict[str, Any]] = {
    "barbell-bench-press": {
        "id": "19",
        "slug": "barbell-bench-press",
        "name": "Barbell Bench Press",
        "primaryMuscles": ["Chest"],
        "secondaryMuscles": ["Triceps", "Shoulders"],
        "equipment": ["Barbell", "Bench"],
        "difficulty": "intermediate",
        "preview": "https://previews.movekit.com/exercises/barbell-bench-press/video.mp4",
        "poster": "https://previews.movekit.com/exercises/barbell-bench-press/poster-thumb.webp",
        "url": "https://movekit.com/exercises/barbell-bench-press",
    },
    "dumbbell-bench-press": {
        "id": "89",
        "slug": "dumbbell-bench-press",
        "name": "Dumbbell Bench Press",
        "primaryMuscles": ["Chest"],
        "secondaryMuscles": ["Triceps", "Shoulders"],
        "equipment": ["Dumbbell", "Bench"],
        "difficulty": "beginner",
        "preview": "https://previews.movekit.com/exercises/dumbbell-bench-press/video.mp4",
        "poster": "https://previews.movekit.com/exercises/dumbbell-bench-press/poster-thumb.webp",
        "url": "https://movekit.com/exercises/dumbbell-bench-press",
    },
    "dumbbell-shoulder-press": {
        "id": "101",
        "slug": "dumbbell-shoulder-press",
        "name": "Dumbbell Shoulder Press",
        "primaryMuscles": ["Shoulders"],
        "secondaryMuscles": ["Triceps"],
        "equipment": ["Dumbbell"],
        "difficulty": "beginner",
        "preview": "https://previews.movekit.com/exercises/dumbbell-shoulder-press/video.mp4",
        "poster": "https://previews.movekit.com/exercises/dumbbell-shoulder-press/poster-thumb.webp",
        "url": "https://movekit.com/exercises/dumbbell-shoulder-press",
    },
    "dumbbell-tricep-kickback": {
        "id": "120",
        "slug": "dumbbell-tricep-kickback",
        "name": "Dumbbell Tricep Kickback",
        "primaryMuscles": ["Triceps"],
        "secondaryMuscles": [],
        "equipment": ["Dumbbell"],
        "difficulty": "beginner",
        "preview": "https://previews.movekit.com/exercises/dumbbell-tricep-kickback/video.mp4",
        "poster": "https://previews.movekit.com/exercises/dumbbell-tricep-kickback/poster-thumb.webp",
        "url": "https://movekit.com/exercises/dumbbell-tricep-kickback",
    },
    "dumbbell-row": {
        "id": "140",
        "slug": "dumbbell-row",
        "name": "Single-Arm Dumbbell Row",
        "primaryMuscles": ["Back"],
        "secondaryMuscles": ["Biceps"],
        "equipment": ["Dumbbell", "Bench"],
        "difficulty": "beginner",
        "preview": "https://previews.movekit.com/exercises/dumbbell-row/video.mp4",
        "poster": "https://previews.movekit.com/exercises/dumbbell-row/poster-thumb.webp",
        "url": "https://movekit.com/exercises/dumbbell-row",
    },
    "pull-up": {
        "id": "141",
        "slug": "pull-up",
        "name": "Pull-Up",
        "primaryMuscles": ["Back"],
        "secondaryMuscles": ["Biceps", "Forearms"],
        "equipment": ["Pull-up Bar"],
        "difficulty": "intermediate",
        "preview": "https://previews.movekit.com/exercises/pull-up/video.mp4",
        "poster": "https://previews.movekit.com/exercises/pull-up/poster-thumb.webp",
        "url": "https://movekit.com/exercises/pull-up",
    },
    "dumbbell-bicep-curl": {
        "id": "155",
        "slug": "dumbbell-bicep-curl",
        "name": "Dumbbell Bicep Curl",
        "primaryMuscles": ["Biceps"],
        "secondaryMuscles": ["Forearms"],
        "equipment": ["Dumbbell"],
        "difficulty": "beginner",
        "preview": "https://previews.movekit.com/exercises/dumbbell-bicep-curl/video.mp4",
        "poster": "https://previews.movekit.com/exercises/dumbbell-bicep-curl/poster-thumb.webp",
        "url": "https://movekit.com/exercises/dumbbell-bicep-curl",
    },
    "plank": {
        "id": "200",
        "slug": "plank",
        "name": "Plank",
        "primaryMuscles": ["Core"],
        "secondaryMuscles": ["Shoulders"],
        "equipment": ["Bodyweight"],
        "difficulty": "beginner",
        "preview": "https://previews.movekit.com/exercises/plank/video.mp4",
        "poster": "https://previews.movekit.com/exercises/plank/poster-thumb.webp",
        "url": "https://movekit.com/exercises/plank",
    },
    "goblet-squat": {
        "id": "210",
        "slug": "goblet-squat",
        "name": "Goblet Squat",
        "primaryMuscles": ["Quadriceps"],
        "secondaryMuscles": ["Glutes", "Core"],
        "equipment": ["Dumbbell"],
        "difficulty": "beginner",
        "preview": "https://previews.movekit.com/exercises/goblet-squat/video.mp4",
        "poster": "https://previews.movekit.com/exercises/goblet-squat/poster-thumb.webp",
        "url": "https://movekit.com/exercises/goblet-squat",
    },
    "dumbbell-romanian-deadlift": {
        "id": "220",
        "slug": "dumbbell-romanian-deadlift",
        "name": "Dumbbell Romanian Deadlift",
        "primaryMuscles": ["Hamstrings"],
        "secondaryMuscles": ["Glutes", "Lower Back"],
        "equipment": ["Dumbbell"],
        "difficulty": "intermediate",
        "preview": "https://previews.movekit.com/exercises/dumbbell-romanian-deadlift/video.mp4",
        "poster": "https://previews.movekit.com/exercises/dumbbell-romanian-deadlift/poster-thumb.webp",
        "url": "https://movekit.com/exercises/dumbbell-romanian-deadlift",
    },
    "glute-bridge": {
        "id": "230",
        "slug": "glute-bridge",
        "name": "Glute Bridge",
        "primaryMuscles": ["Glutes"],
        "secondaryMuscles": ["Hamstrings"],
        "equipment": ["Bodyweight"],
        "difficulty": "beginner",
        "preview": "https://previews.movekit.com/exercises/glute-bridge/video.mp4",
        "poster": "https://previews.movekit.com/exercises/glute-bridge/poster-thumb.webp",
        "url": "https://movekit.com/exercises/glute-bridge",
    },
    "standing-calf-raise": {
        "id": "240",
        "slug": "standing-calf-raise",
        "name": "Standing Calf Raise",
        "primaryMuscles": ["Calves"],
        "secondaryMuscles": [],
        "equipment": ["Bodyweight"],
        "difficulty": "beginner",
        "preview": "https://previews.movekit.com/exercises/standing-calf-raise/video.mp4",
        "poster": "https://previews.movekit.com/exercises/standing-calf-raise/poster-thumb.webp",
        "url": "https://movekit.com/exercises/standing-calf-raise",
    },
}


class FakeMoveKitMCPClient:
    """Offline fake matching MoveKitMCPClient's async surface."""

    async def list_tools(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "search_exercises",
                "description": "Search exercises by muscle or equipment.",
                "inputSchema": {
                    "type": "object",
                    "properties": {"muscle": {"type": "string"}},
                },
            },
            {
                "name": "get_exercise",
                "description": "Get metadata for one exercise.",
                "inputSchema": {
                    "type": "object",
                    "properties": {"idOrSlug": {"type": "string"}},
                    "required": ["idOrSlug"],
                },
            },
        ]

    async def call_tool(
        self, name: str, arguments: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        args = arguments or {}
        if name == "search_exercises":
            return {"exercises": await self.search_exercises(**args)}
        if name == "get_exercise":
            return {"exercise": await self.get_exercise(args["idOrSlug"])}
        raise ValueError(f"Unexpected tool: {name}")

    async def search_exercises(
        self,
        *,
        query: str | None = None,
        muscle: str | None = None,
        equipment: str | None = None,
        limit: int = 8,
    ) -> list[dict[str, Any]]:
        results = []
        for ex in FAKE_CATALOG.values():
            if muscle and muscle not in ex["primaryMuscles"]:
                continue
            if equipment and equipment not in ex["equipment"]:
                continue
            if query and query.lower() not in ex["name"].lower():
                continue
            results.append(
                {
                    "id": ex["id"],
                    "name": ex["name"],
                    "muscles": ex["primaryMuscles"],
                    "equipment": ex["equipment"],
                    "poster": ex["poster"],
                    "preview": ex["preview"],
                    "url": ex["url"],
                }
            )
        return results[:limit]

    async def get_exercise(self, id_or_slug: str) -> dict[str, Any]:
        return FAKE_CATALOG[id_or_slug]

    async def get_exercise_cues(self, id_or_slug: str) -> dict[str, Any]:
        return {
            "exercise": {
                "slug": id_or_slug,
                "instructions": ["Brace your core and control the eccentric phase."],
                "commonMistakes": ["Rushing the lowering phase."],
            }
        }

    async def check_coverage(
        self, names: list[str], *, equipment: str | None = None
    ) -> dict[str, Any]:
        results = []
        by_name = {v["name"].lower(): v for v in FAKE_CATALOG.values()}
        for raw in names:
            found = by_name.get(raw.lower())
            if found:
                results.append(
                    {
                        "name": raw,
                        "status": "exact",
                        "match": found["slug"],
                        "matchName": found["name"],
                    }
                )
            else:
                results.append({"name": raw, "status": "missing"})
        return {"results": results}


class FakeOpenAIClient:
    """Deterministic stub for AsyncOpenAI chat completions."""

    def __init__(self, responses: list[Any]) -> None:
        self._responses = list(responses)
        self.calls = 0
        self.chat = SimpleNamespace(
            completions=SimpleNamespace(create=self._create)
        )

    async def _create(self, **kwargs: Any) -> Any:
        self.calls += 1
        return self._responses.pop(0)


def test_balance_detects_push_only_imbalance() -> None:
    exercises = [
        PlannedExercise(
            id="1",
            slug="barbell-bench-press",
            name="Barbell Bench Press",
            primary_muscles=("Chest",),
            secondary_muscles=("Triceps",),
            sets=4,
        ),
        PlannedExercise(
            id="2",
            slug="dumbbell-shoulder-press",
            name="Dumbbell Shoulder Press",
            primary_muscles=("Shoulders",),
            sets=3,
        ),
    ]
    report = analyze_balance(exercises)
    assert not report.is_balanced
    assert "Back" in report.suggested_muscles
    assert any("zero pulling" in w.lower() for w in report.warnings)


def test_balance_passes_for_balanced_full_body() -> None:
    exercises = [
        PlannedExercise(
            id="1",
            slug="dumbbell-bench-press",
            name="Dumbbell Bench Press",
            primary_muscles=("Chest",),
            sets=4,
        ),
        PlannedExercise(
            id="2",
            slug="dumbbell-row",
            name="Single-Arm Dumbbell Row",
            primary_muscles=("Back",),
            sets=4,
        ),
        PlannedExercise(
            id="3",
            slug="goblet-squat",
            name="Goblet Squat",
            primary_muscles=("Quadriceps",),
            sets=4,
        ),
        PlannedExercise(
            id="4",
            slug="dumbbell-romanian-deadlift",
            name="Dumbbell Romanian Deadlift",
            primary_muscles=("Hamstrings",),
            secondary_muscles=("Glutes",),
            sets=4,
        ),
    ]
    report = analyze_balance(exercises)
    assert report.is_balanced
    assert report.push_pull_ratio == 1.0
    assert report.warnings == ()


def test_deterministic_plan_builds_unique_balanced_ppl() -> None:
    client = FakeMoveKitMCPClient()
    days, report = asyncio.run(
        build_deterministic_plan(client, split="push-pull-legs", equipment="Dumbbell")
    )
    assert len(days) == 3
    all_slugs = [ex.slug for d in days for ex in d.exercises]
    assert len(all_slugs) == len(set(all_slugs))
    assert report.total_exercises >= 9
    md = format_plan_markdown("Push Pull Legs Plan", days, report)
    assert "Muscle Balance Audit" in md
    assert "previews.movekit.com" in md


def test_audit_exercise_list_flags_missing_pull_and_recommends_back() -> None:
    client = FakeMoveKitMCPClient()
    result = asyncio.run(
        audit_exercise_list(
            client,
            ["Barbell Bench Press", "Unknown Custom Move"],
            equipment="Dumbbell",
        )
    )
    assert len(result["matched"]) == 1
    assert result["unmatched"] == ["Unknown Custom Move"]
    assert not result["balance"]["balanced"]
    assert any(r["name"] == "Single-Arm Dumbbell Row" for r in result["recommended_additions"])


def test_llm_coach_dispatches_mcp_and_local_balance_tools() -> None:
    mcp_client = FakeMoveKitMCPClient()
    tc_search = SimpleNamespace(
        id="call_1",
        function=SimpleNamespace(
            name="search_exercises",
            arguments=json.dumps({"muscle": "Chest"}),
        ),
    )
    tc_balance = SimpleNamespace(
        id="call_2",
        function=SimpleNamespace(
            name="analyze_workout_balance",
            arguments=json.dumps(
                {
                    "exercises": [
                        {"name": "Dumbbell Bench Press", "primary_muscles": ["Chest"], "sets": 4},
                        {"name": "Single-Arm Dumbbell Row", "primary_muscles": ["Back"], "sets": 4},
                    ]
                }
            ),
        ),
    )
    first_turn = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="", tool_calls=[tc_search, tc_balance]))]
    )
    final_turn = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content="Balanced upper-body workout built with MoveKit previews.",
                    tool_calls=[],
                )
            )
        ]
    )
    fake_openai = FakeOpenAIClient([first_turn, final_turn])

    result = asyncio.run(
        run_llm_coach(
            mcp_client,
            "Build a balanced chest and back session",
            openai_client=fake_openai,
            model="gpt-4o-mini",
            max_tool_calls=4,
        )
    )
    assert result.tool_calls_made == ["search_exercises", "analyze_workout_balance"]
    assert "Balanced upper-body workout" in result.answer
    assert fake_openai.calls == 2


def test_llm_coach_respects_tool_budget() -> None:
    mcp_client = FakeMoveKitMCPClient()
    tc = SimpleNamespace(
        id="call_loop",
        function=SimpleNamespace(name="search_exercises", arguments=json.dumps({"muscle": "Chest"})),
    )
    loop_turn = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="", tool_calls=[tc]))]
    )
    final_turn = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="Done within budget.", tool_calls=[]))]
    )
    fake_openai = FakeOpenAIClient([loop_turn, final_turn])

    result = asyncio.run(
        run_llm_coach(
            mcp_client,
            "Find chest exercises",
            openai_client=fake_openai,
            max_tool_calls=1,
        )
    )
    assert len(result.tool_calls_made) == 1
    assert result.answer == "Done within budget."


def test_extract_payload_and_truncate_helpers() -> None:
    structured = SimpleNamespace(structuredContent={"count": 2}, content=[])
    assert extract_tool_payload(structured) == {"count": 2}

    text_only = SimpleNamespace(
        structuredContent=None,
        content=[SimpleNamespace(text='{"ok": true}')],
    )
    assert extract_tool_payload(text_only) == {"ok": True}

    long_str = "x" * 50
    clipped = truncate_text(long_str, max_chars=20)
    assert clipped.startswith("x" * 20)
    assert "truncated 30 characters" in clipped


def test_cli_parser_defaults() -> None:
    args = build_parser().parse_args(["--no-llm", "--split", "full-body", "--equipment", "Dumbbell"])
    assert args.no_llm is True
    assert args.split == "full-body"
    assert args.equipment == "Dumbbell"
