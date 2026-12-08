"""Workout coach agent combining MoveKit MCP tools with OpenAI tool calling."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from openai import AsyncOpenAI

from balance import (
    SPLIT_TEMPLATES,
    BalanceReport,
    PlannedExercise,
    WorkoutDay,
    analyze_balance,
)
from mcp_client import MoveKitMCPClient

DEFAULT_MODEL = "gpt-4o-mini"
DEFAULT_MAX_TOOL_CALLS = 8
MAX_TOOL_RESULT_CHARS = 8_000

EXPOSED_MCP_TOOLS = {
    "search_exercises",
    "get_exercise",
    "get_exercise_cues",
    "list_filters",
    "find_alternatives",
    "check_coverage",
}

LOCAL_BALANCE_TOOL_SCHEMA: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "analyze_workout_balance",
        "description": (
            "Deterministically check push/pull ratio, quad/posterior leg balance, "
            "and weighted muscle volume for a proposed list of exercises."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "exercises": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "slug": {"type": "string"},
                            "name": {"type": "string"},
                            "primary_muscles": {
                                "type": "array",
                                "items": {"type": "string"},
                            },
                            "secondary_muscles": {
                                "type": "array",
                                "items": {"type": "string"},
                            },
                            "sets": {"type": "integer", "minimum": 1, "maximum": 10},
                        },
                        "required": ["name", "primary_muscles"],
                    },
                }
            },
            "required": ["exercises"],
        },
    },
}

SYSTEM_PROMPT = (
    "You are a concise, practical strength and conditioning workout coach. "
    "Always ground exercise names, muscles, equipment, and preview MP4 URLs "
    "in live MoveKit MCP tool calls instead of guessing from memory. "
    "Before finalizing a multi-exercise routine, call analyze_workout_balance "
    "to verify push/pull and lower-body balance. If an imbalance is reported, "
    "swap or add an exercise from search_exercises or find_alternatives. "
    "Note that public MoveKit preview URLs are watermarked previews for evaluation, "
    "and remind the user that workout plans are informational and not medical advice."
)


def truncate_text(text: str, max_chars: int = MAX_TOOL_RESULT_CHARS) -> str:
    if len(text) <= max_chars:
        return text
    return f"{text[:max_chars]}\n[truncated {len(text) - max_chars} characters]"


def _slug_from_item(item: dict[str, Any]) -> str:
    if item.get("slug"):
        return str(item["slug"])
    url = str(item.get("url") or "")
    if "/exercises/" in url:
        return url.split("/exercises/", 1)[1].split("?", 1)[0].strip("/")
    return str(item.get("id") or item.get("name", "")).lower().replace(" ", "-")


async def build_deterministic_plan(
    client: MoveKitMCPClient,
    *,
    split: str = "push-pull-legs",
    equipment: str | None = None,
    include_cues: bool = True,
) -> tuple[list[WorkoutDay], BalanceReport]:
    """Build a structured, muscle-balanced plan directly from MoveKit MCP tools."""
    template = SPLIT_TEMPLATES.get(split)
    if not template:
        valid = ", ".join(sorted(SPLIT_TEMPLATES))
        raise ValueError(f"Unknown split '{split}'. Choose from: {valid}")

    used_slugs: set[str] = set()
    search_cache: dict[tuple[str, str | None], list[dict[str, Any]]] = {}
    days: list[WorkoutDay] = []
    all_exercises: list[PlannedExercise] = []

    for day_label, target_muscles in template:
        day_items: list[PlannedExercise] = []
        for idx, muscle in enumerate(target_muscles):
            cache_key = (muscle, equipment)
            if cache_key not in search_cache:
                candidates = await client.search_exercises(
                    muscle=muscle,
                    equipment=equipment,
                    limit=15,
                )
                if not candidates and equipment:
                    candidates = await client.search_exercises(muscle=muscle, limit=15)
                search_cache[cache_key] = candidates
            candidates = search_cache[cache_key]

            primary_matches = [
                c for c in candidates if muscle in (c.get("muscles") or [])
            ]
            ordered_candidates = primary_matches + [
                c for c in candidates if c not in primary_matches
            ]

            chosen: dict[str, Any] | None = None
            for cand in ordered_candidates:
                slug = _slug_from_item(cand)
                if slug not in used_slugs:
                    chosen = cand
                    used_slugs.add(slug)
                    break

            if not chosen:
                continue

            slug = _slug_from_item(chosen)
            detail: dict[str, Any] = {}
            cues_list: tuple[str, ...] = ()
            if include_cues and idx == 0:
                try:
                    cues_payload = await client.get_exercise_cues(slug)
                    detail = dict(cues_payload.get("exercise") or cues_payload)
                    raw_cues = (
                        detail.get("instructions")
                        or detail.get("cues")
                        or []
                    )
                    if isinstance(raw_cues, list):
                        cues_list = tuple(str(c) for c in raw_cues[:2])
                except RuntimeError:
                    detail = {}

            is_compound = idx < 2
            planned = PlannedExercise(
                id=str(detail.get("id") or chosen.get("id") or ""),
                slug=slug,
                name=str(detail.get("name") or chosen.get("name") or slug),
                primary_muscles=tuple(
                    detail.get("primaryMuscles") or chosen.get("muscles") or [muscle]
                ),
                secondary_muscles=tuple(detail.get("secondaryMuscles") or ()),
                equipment=tuple(
                    detail.get("equipment") or chosen.get("equipment") or ()
                ),
                difficulty=str(detail.get("difficulty") or "intermediate"),
                sets=4 if is_compound else 3,
                reps="6-10" if is_compound else "10-15",
                rest_seconds=120 if is_compound else 75,
                preview_url=str(detail.get("preview") or chosen.get("preview") or ""),
                poster_url=str(detail.get("poster") or chosen.get("poster") or ""),
                page_url=str(detail.get("url") or chosen.get("url") or ""),
                cues=cues_list,
            )
            day_items.append(planned)
            all_exercises.append(planned)
        days.append(WorkoutDay(label=day_label, exercises=tuple(day_items)))

    report = analyze_balance(all_exercises)
    return days, report


async def audit_exercise_list(
    client: MoveKitMCPClient,
    exercise_names: list[str],
    *,
    equipment: str | None = None,
) -> dict[str, Any]:
    """Verify exercise names against MoveKit, run balance audit, and suggest fills."""
    coverage = await client.check_coverage(exercise_names)
    results = list(coverage.get("results") or [])

    matched_slugs: list[tuple[str, str]] = []
    unmatched: list[str] = []
    for entry in results:
        status = str(entry.get("status") or "")
        match_slug = str(entry.get("match") or "")
        if status in {"exact", "close"} and match_slug:
            matched_slugs.append((match_slug, str(entry.get("matchName") or entry.get("name") or match_slug)))
        else:
            unmatched.append(str(entry.get("name") or ""))

    resolved: list[PlannedExercise] = []
    for slug, fallback_name in matched_slugs:
        detail = await client.get_exercise(slug)
        resolved.append(
            PlannedExercise(
                id=str(detail.get("id") or ""),
                slug=slug,
                name=str(detail.get("name") or fallback_name),
                primary_muscles=tuple(detail.get("primaryMuscles") or ()),
                secondary_muscles=tuple(detail.get("secondaryMuscles") or ()),
                equipment=tuple(detail.get("equipment") or ()),
                sets=3,
                reps="8-12",
                preview_url=str(detail.get("preview") or ""),
                poster_url=str(detail.get("poster") or ""),
                page_url=str(detail.get("url") or ""),
            )
        )

    report = analyze_balance(resolved)
    recommendations: list[dict[str, Any]] = []
    for muscle in report.suggested_muscles[:2]:
        recs = await client.search_exercises(
            muscle=muscle, equipment=equipment, limit=6
        )
        primary_recs = [r for r in recs if muscle in (r.get("muscles") or [])]
        recommendations.extend((primary_recs or recs)[:2])

    return {
        "matched": [ex.to_dict() for ex in resolved],
        "unmatched": unmatched,
        "balance": report.to_dict(),
        "recommended_additions": recommendations,
    }


@dataclass(frozen=True)
class CoachRunResult:
    answer: str
    tool_calls_made: list[str]
    model: str


def _mcp_tools_to_openai(mcp_tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    converted: list[dict[str, Any]] = []
    for tool in mcp_tools:
        if tool["name"] not in EXPOSED_MCP_TOOLS:
            continue
        schema = tool.get("inputSchema") or {"type": "object", "properties": {}}
        converted.append(
            {
                "type": "function",
                "function": {
                    "name": tool["name"],
                    "description": tool.get("description", ""),
                    "parameters": schema,
                },
            }
        )
    converted.append(LOCAL_BALANCE_TOOL_SCHEMA)
    return converted


def _run_local_balance_tool(arguments: dict[str, Any]) -> dict[str, Any]:
    raw_items = arguments.get("exercises") or []
    planned: list[PlannedExercise] = []
    for idx, item in enumerate(raw_items):
        if not isinstance(item, dict):
            continue
        planned.append(
            PlannedExercise(
                id=str(idx + 1),
                slug=str(item.get("slug") or item.get("name", f"ex-{idx}")),
                name=str(item.get("name") or f"Exercise {idx + 1}"),
                primary_muscles=tuple(item.get("primary_muscles") or ()),
                secondary_muscles=tuple(item.get("secondary_muscles") or ()),
                sets=int(item.get("sets") or 3),
            )
        )
    return analyze_balance(planned).to_dict()


async def run_llm_coach(
    mcp_client: MoveKitMCPClient,
    prompt: str,
    *,
    openai_client: AsyncOpenAI,
    model: str = DEFAULT_MODEL,
    max_tool_calls: int = DEFAULT_MAX_TOOL_CALLS,
) -> CoachRunResult:
    """Run an OpenAI tool-calling loop wired to MoveKit MCP plus balance checks."""
    discovered = await mcp_client.list_tools()
    openai_tools = _mcp_tools_to_openai(discovered)

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": prompt},
    ]
    tool_calls_made: list[str] = []

    while len(tool_calls_made) < max_tool_calls:
        response = await openai_client.chat.completions.create(
            model=model,
            messages=messages,
            tools=openai_tools,
            tool_choice="auto",
        )
        message = response.choices[0].message
        tool_calls = getattr(message, "tool_calls", None) or []

        if not tool_calls:
            return CoachRunResult(
                answer=message.content or "",
                tool_calls_made=tool_calls_made,
                model=model,
            )

        messages.append(
            {
                "role": "assistant",
                "content": message.content or "",
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        },
                    }
                    for tc in tool_calls
                ],
            }
        )

        for tc in tool_calls:
            fn_name = tc.function.name
            if len(tool_calls_made) >= max_tool_calls:
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": json.dumps(
                            {"error": "Tool call budget reached; finalize the plan."}
                        ),
                    }
                )
                continue

            tool_calls_made.append(fn_name)
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {}

            try:
                if fn_name == "analyze_workout_balance":
                    result_obj = _run_local_balance_tool(args)
                elif fn_name in EXPOSED_MCP_TOOLS:
                    result_obj = await mcp_client.call_tool(fn_name, args)
                else:
                    result_obj = {"error": f"Unsupported tool: {fn_name}"}
            except Exception as exc:
                result_obj = {"error": str(exc)}

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": truncate_text(json.dumps(result_obj)),
                }
            )

    final_response = await openai_client.chat.completions.create(
        model=model,
        messages=messages,
    )
    return CoachRunResult(
        answer=final_response.choices[0].message.content or "",
        tool_calls_made=tool_calls_made,
        model=model,
    )
