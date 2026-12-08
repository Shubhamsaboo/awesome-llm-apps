"""Deterministic workout structure and muscle-balance analyzer."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

PUSH_MUSCLES = {"Chest", "Shoulders", "Triceps"}
PULL_MUSCLES = {"Back", "Biceps", "Trapezius", "Rear Delts"}
ANTERIOR_LEG_MUSCLES = {"Quadriceps"}
POSTERIOR_LEG_MUSCLES = {"Hamstrings", "Glutes"}
UPPER_MUSCLES = PUSH_MUSCLES | PULL_MUSCLES | {"Forearms", "Neck"}
LOWER_MUSCLES = ANTERIOR_LEG_MUSCLES | POSTERIOR_LEG_MUSCLES | {"Calves", "Adductors", "Tibialis"}

SECONDARY_WEIGHT = 0.45

SPLIT_TEMPLATES: dict[str, list[tuple[str, list[str]]]] = {
    "push-pull-legs": [
        ("Day 1: Push", ["Chest", "Shoulders", "Chest", "Triceps"]),
        ("Day 2: Pull", ["Back", "Back", "Biceps", "Core"]),
        ("Day 3: Legs", ["Quadriceps", "Hamstrings", "Glutes", "Calves"]),
    ],
    "upper-lower": [
        ("Day 1: Upper A", ["Chest", "Back", "Shoulders", "Biceps"]),
        ("Day 2: Lower A", ["Quadriceps", "Hamstrings", "Glutes", "Core"]),
        ("Day 3: Upper B", ["Back", "Chest", "Triceps", "Shoulders"]),
        ("Day 4: Lower B", ["Hamstrings", "Quadriceps", "Calves", "Core"]),
    ],
    "full-body": [
        ("Day 1: Full Body A", ["Quadriceps", "Chest", "Back", "Core"]),
        ("Day 2: Full Body B", ["Hamstrings", "Shoulders", "Back", "Triceps"]),
        ("Day 3: Full Body C", ["Glutes", "Chest", "Biceps", "Core"]),
    ],
}


@dataclass(frozen=True)
class PlannedExercise:
    id: str
    slug: str
    name: str
    primary_muscles: tuple[str, ...]
    secondary_muscles: tuple[str, ...] = ()
    equipment: tuple[str, ...] = ()
    difficulty: str = "intermediate"
    sets: int = 3
    reps: str = "8-12"
    rest_seconds: int = 90
    preview_url: str = ""
    poster_url: str = ""
    page_url: str = ""
    cues: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "slug": self.slug,
            "name": self.name,
            "primary_muscles": list(self.primary_muscles),
            "secondary_muscles": list(self.secondary_muscles),
            "equipment": list(self.equipment),
            "difficulty": self.difficulty,
            "sets": self.sets,
            "reps": self.reps,
            "rest_seconds": self.rest_seconds,
            "preview_url": self.preview_url,
            "poster_url": self.poster_url,
            "page_url": self.page_url,
            "cues": list(self.cues),
        }


@dataclass(frozen=True)
class WorkoutDay:
    label: str
    exercises: tuple[PlannedExercise, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "exercises": [ex.to_dict() for ex in self.exercises],
        }


@dataclass(frozen=True)
class BalanceReport:
    total_exercises: int
    total_sets: int
    muscle_volume: dict[str, float]
    push_sets: float
    pull_sets: float
    push_pull_ratio: float | None
    quad_sets: float
    posterior_leg_sets: float
    upper_sets: float
    lower_sets: float
    warnings: tuple[str, ...] = field(default_factory=tuple)
    suggested_muscles: tuple[str, ...] = field(default_factory=tuple)

    @property
    def is_balanced(self) -> bool:
        return len(self.warnings) == 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "balanced": self.is_balanced,
            "total_exercises": self.total_exercises,
            "total_sets": self.total_sets,
            "muscle_volume": self.muscle_volume,
            "push_sets": self.push_sets,
            "pull_sets": self.pull_sets,
            "push_pull_ratio": self.push_pull_ratio,
            "quad_sets": self.quad_sets,
            "posterior_leg_sets": self.posterior_leg_sets,
            "upper_sets": self.upper_sets,
            "lower_sets": self.lower_sets,
            "warnings": list(self.warnings),
            "suggested_muscles": list(self.suggested_muscles),
        }


def analyze_balance(exercises: list[PlannedExercise]) -> BalanceReport:
    """Compute weighted muscle volume and flag structural training imbalances."""
    volume: dict[str, float] = {}
    push_sets = 0.0
    pull_sets = 0.0
    quad_sets = 0.0
    posterior_leg_sets = 0.0
    upper_sets = 0.0
    lower_sets = 0.0
    total_sets = 0

    for ex in exercises:
        sets = max(1, ex.sets)
        total_sets += sets
        primaries = set(ex.primary_muscles)
        secondaries = set(ex.secondary_muscles) - primaries

        for muscle in primaries:
            volume[muscle] = round(volume.get(muscle, 0.0) + sets, 2)
        for muscle in secondaries:
            volume[muscle] = round(volume.get(muscle, 0.0) + sets * SECONDARY_WEIGHT, 2)

        if primaries & PUSH_MUSCLES:
            push_sets += sets
        if primaries & PULL_MUSCLES:
            pull_sets += sets
        if primaries & ANTERIOR_LEG_MUSCLES:
            quad_sets += sets
        if primaries & POSTERIOR_LEG_MUSCLES:
            posterior_leg_sets += sets
        if primaries & UPPER_MUSCLES:
            upper_sets += sets
        if primaries & LOWER_MUSCLES:
            lower_sets += sets

    warnings: list[str] = []
    suggested: list[str] = []

    push_pull_ratio: float | None = None
    if push_sets > 0 and pull_sets > 0:
        push_pull_ratio = round(push_sets / pull_sets, 2)
        if push_pull_ratio > 1.5:
            warnings.append(
                f"Push-heavy upper body (push/pull ratio {push_pull_ratio}:1). Add pulling volume."
            )
            suggested.append("Back")
        elif push_pull_ratio < 0.67:
            warnings.append(
                f"Pull-heavy upper body (push/pull ratio {push_pull_ratio}:1). Add pressing volume."
            )
            suggested.append("Chest")
    elif push_sets > 0 and pull_sets == 0:
        warnings.append("Upper body has pressing exercises with zero pulling volume.")
        suggested.append("Back")
    elif pull_sets > 0 and push_sets == 0:
        warnings.append("Upper body has pulling exercises with zero pressing volume.")
        suggested.append("Chest")

    if quad_sets > 0 and posterior_leg_sets == 0:
        warnings.append("Lower body targets quadriceps without hamstrings or glutes.")
        suggested.append("Hamstrings")
    elif posterior_leg_sets > 0 and quad_sets == 0:
        warnings.append("Lower body targets hamstrings/glutes without quadriceps.")
        suggested.append("Quadriceps")

    if len(exercises) >= 6 and lower_sets == 0:
        warnings.append("Multi-day routine includes no lower-body exercises.")
        suggested.extend(["Quadriceps", "Hamstrings"])

    sorted_volume = dict(sorted(volume.items(), key=lambda kv: (-kv[1], kv[0])))
    dedup_suggested = tuple(dict.fromkeys(suggested))

    return BalanceReport(
        total_exercises=len(exercises),
        total_sets=total_sets,
        muscle_volume=sorted_volume,
        push_sets=push_sets,
        pull_sets=pull_sets,
        push_pull_ratio=push_pull_ratio,
        quad_sets=quad_sets,
        posterior_leg_sets=posterior_leg_sets,
        upper_sets=upper_sets,
        lower_sets=lower_sets,
        warnings=tuple(warnings),
        suggested_muscles=dedup_suggested,
    )


def format_plan_markdown(
    title: str, days: list[WorkoutDay], report: BalanceReport
) -> str:
    """Render a workout plan and its balance check as clean Markdown."""
    lines = [f"# {title}", ""]
    for day in days:
        lines.append(f"## {day.label}")
        lines.append("")
        lines.append("| Exercise | Primary Muscles | Equipment | Sets x Reps | Rest | Preview |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for ex in day.exercises:
            muscles = ", ".join(ex.primary_muscles) or "General"
            equip = ", ".join(ex.equipment) or "Bodyweight"
            preview = f"[MP4]({ex.preview_url})" if ex.preview_url else "N/A"
            lines.append(
                f"| {ex.name} | {muscles} | {equip} | {ex.sets} x {ex.reps} | {ex.rest_seconds}s | {preview} |"
            )
        lines.append("")
        cued = [ex for ex in day.exercises if ex.cues]
        if cued:
            lines.append("Key form cues:")
            for ex in cued:
                lines.append(f"- **{ex.name}**: {ex.cues[0]}")
            lines.append("")

    lines.append("## Muscle Balance Audit")
    lines.append("")
    status = "Balanced" if report.is_balanced else "Needs adjustment"
    lines.append(f"- Status: **{status}** ({report.total_exercises} exercises, {report.total_sets} total sets)")
    if report.push_pull_ratio is not None:
        lines.append(
            f"- Push / Pull primary sets: {report.push_sets:.0f} / {report.pull_sets:.0f} (ratio {report.push_pull_ratio}:1)"
        )
    if report.muscle_volume:
        top_muscles = ", ".join(f"{m}: {v}" for m, v in list(report.muscle_volume.items())[:8])
        lines.append(f"- Weighted set volume: {top_muscles}")
    for warning in report.warnings:
        lines.append(f"- Warning: {warning}")
    lines.append("")
    lines.append(
        "_Note: Public preview links from MoveKit are watermarked looping H.264 MP4s for development and evaluation. Not medical advice._"
    )
    return "\n".join(lines)
