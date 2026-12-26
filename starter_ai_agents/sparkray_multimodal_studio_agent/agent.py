"""Budget-guarded multimodal studio agent built on the official SparkRay Python SDK.

Workflow:
1. Build a deterministic asset brief (hero visual + optional narration track) from a concept.
2. Call `POST /api/v1/jobs/quote` (free, read-only) for every planned asset.
3. Sum exact `Decimal` USD worst-case costs and enforce `max_cost_usd` before spending anything.
4. In default `--dry-run` mode, print the USD quote breakdown and exit with $0 spend.
5. With `--execute`, submit guarded tasks (`expectedCost` + `Idempotency-Key`), poll until
   terminal (`review_pending`-safe), and write a JSON manifest of output URLs and settled USD costs.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from dataclasses import asdict, dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, Mapping, Sequence

from sparkray import (
    SparkRayBudgetExceededError,
    SparkRayClient,
    check_quote,
    output_urls,
    parse_usd,
)

DEFAULT_IMAGE_MODEL = "flux/schnell"
DEFAULT_AUDIO_MODEL = "elevenlabs/tts-v3"
DEFAULT_MAX_COST_USD = "0.25"


@dataclass(frozen=True)
class AssetSpec:
    """One planned multimodal asset in a studio run."""

    name: str
    modality: str
    model: str
    input_data: dict[str, Any]


@dataclass(frozen=True)
class QuotedAsset:
    """Validated free USD quote for a single planned asset."""

    name: str
    modality: str
    model: str
    amount_usd: str
    worst_case_usd: str
    input_data: dict[str, Any]


@dataclass(frozen=True)
class PipelineQuote:
    """Aggregate free USD quote plan across all planned assets."""

    concept: str
    assets: list[QuotedAsset]
    total_amount_usd: str
    total_worst_case_usd: str
    max_cost_usd: str


@dataclass(frozen=True)
class AssetResult:
    """Completed asset output record."""

    name: str
    modality: str
    model: str
    task_id: str
    state: str
    cost_usd: str
    settled: bool
    urls: list[str]


def build_asset_specs(
    concept: str,
    *,
    include_audio: bool = True,
    env: Mapping[str, str] | None = None,
) -> list[AssetSpec]:
    """Create deterministic image (and optional narration audio) specs from a concept."""
    cleaned = concept.strip()
    if not cleaned:
        raise ValueError("concept must not be empty")

    source = env if env is not None else os.environ
    image_model = source.get("SPARKRAY_IMAGE_MODEL", DEFAULT_IMAGE_MODEL).strip() or DEFAULT_IMAGE_MODEL
    audio_model = source.get("SPARKRAY_AUDIO_MODEL", DEFAULT_AUDIO_MODEL).strip() or DEFAULT_AUDIO_MODEL

    specs = [
        AssetSpec(
            name="hero_image",
            modality="image",
            model=image_model,
            input_data={
                "prompt": f"Editorial studio key visual for: {cleaned}",
                "aspect_ratio": "16:9",
            },
        )
    ]
    if include_audio:
        specs.append(
            AssetSpec(
                name="voiceover",
                modality="audio",
                model=audio_model,
                input_data={
                    "text": f"Introducing {cleaned}. Built with predictable per-request USD pricing.",
                },
            )
        )
    return specs


def estimate_pipeline_cost(
    client: SparkRayClient,
    concept: str,
    specs: Sequence[AssetSpec],
    *,
    max_cost_usd: str,
) -> PipelineQuote:
    """Fetch free USD quotes for all assets and fail closed if aggregate worst-case exceeds budget."""
    cap = parse_usd(max_cost_usd)
    if cap is None or cap <= Decimal("0"):
        raise ValueError("max_cost_usd must be a positive decimal USD amount (for example: 0.25)")

    quoted_assets: list[QuotedAsset] = []
    total_amount = Decimal("0")
    total_worst_case = Decimal("0")

    for spec in specs:
        raw_quote = client.quote_task(model=spec.model, input_data=spec.input_data)
        checked = check_quote(raw_quote)
        amount_dec = parse_usd(checked.amount_usd)
        worst_dec = parse_usd(checked.worst_case_usd)
        if amount_dec is None or worst_dec is None:
            raise ValueError(f"Unparseable USD quote for {spec.model}")
        total_amount += amount_dec
        total_worst_case += worst_dec
        quoted_assets.append(
            QuotedAsset(
                name=spec.name,
                modality=spec.modality,
                model=spec.model,
                amount_usd=checked.amount_usd,
                worst_case_usd=checked.worst_case_usd,
                input_data=spec.input_data,
            )
        )

    check_quote(
        {"amountUsd": str(total_amount), "maxAmountUsd": str(total_worst_case), "currency": "USD"},
        max_cost_usd=max_cost_usd,
    )

    return PipelineQuote(
        concept=concept,
        assets=quoted_assets,
        total_amount_usd=str(total_amount),
        total_worst_case_usd=str(total_worst_case),
        max_cost_usd=str(cap),
    )


def run_guarded_pipeline(
    client: SparkRayClient,
    concept: str,
    *,
    include_audio: bool = True,
    max_cost_usd: str = DEFAULT_MAX_COST_USD,
    execute: bool = False,
    timeout_seconds: float = 300.0,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Quote all assets, enforce the aggregate USD cap, and optionally execute guarded tasks."""
    specs = build_asset_specs(concept, include_audio=include_audio, env=env)
    plan = estimate_pipeline_cost(client, concept, specs, max_cost_usd=max_cost_usd)

    if not execute:
        return {
            "mode": "dry_run",
            "plan": asdict(plan),
            "results": [],
        }

    results: list[AssetResult] = []
    for asset in plan.assets:
        idempotency_key = str(uuid.uuid4())
        created = client.create_task(
            model=asset.model,
            input_data=asset.input_data,
            expected_cost=asset.amount_usd,
            idempotency_key=idempotency_key,
        )
        finished = client.wait_for_terminal(
            created["taskId"],
            timeout_seconds=timeout_seconds,
            raise_on_failure=True,
        )
        results.append(
            AssetResult(
                name=asset.name,
                modality=asset.modality,
                model=asset.model,
                task_id=finished["taskId"],
                state=finished["state"],
                cost_usd=str(finished.get("cost") or asset.amount_usd),
                settled=bool(finished.get("settled", False)),
                urls=output_urls(finished),
            )
        )

    return {
        "mode": "executed",
        "plan": asdict(plan),
        "results": [asdict(item) for item in results],
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="SparkRay multimodal studio agent with mandatory free USD quotes and spend caps.",
    )
    parser.add_argument("concept", help="Creative concept to turn into a hero visual and optional voiceover.")
    parser.add_argument(
        "--max-cost-usd",
        default=os.environ.get("SPARKRAY_MAX_COST_USD", DEFAULT_MAX_COST_USD),
        help="Maximum allowed aggregate USD spend (default: 0.25).",
    )
    parser.add_argument(
        "--image-only",
        action="store_true",
        help="Generate only the hero image asset (skip voiceover audio).",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Submit paid tasks after verifying the quote is within --max-cost-usd (omit for free dry-run).",
    )
    parser.add_argument(
        "--manifest-out",
        type=Path,
        default=None,
        help="Optional path to save the JSON quote/output manifest.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    base_url = os.environ.get("SPARKRAY_API_BASE_URL", "https://api.sparkray.ai")
    with SparkRayClient(base_url=base_url) as client:
        report = run_guarded_pipeline(
            client,
            args.concept,
            include_audio=not args.image_only,
            max_cost_usd=args.max_cost_usd,
            execute=args.execute,
        )

    formatted = json.dumps(report, indent=2)
    if args.manifest_out is not None:
        args.manifest_out.parent.mkdir(parents=True, exist_ok=True)
        args.manifest_out.write_text(f"{formatted}\n", encoding="utf-8")
    print(formatted)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
