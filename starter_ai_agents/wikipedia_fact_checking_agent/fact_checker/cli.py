"""Command-line entrypoint for the Wikipedia Fact-Checking Agent."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from .claims import extract_claims, format_markdown
from .config import Settings, load_settings
from .verifier import AgentFactChecker, DirectFactChecker


def _default_wv_client(settings: Settings) -> Any:
    from wikivectors import WikiVectors

    return WikiVectors(
        api_key=settings.wikivectors_key,
        base_url=settings.wikivectors_base_url,
        timeout=settings.timeout_s,
    )


def _default_openai_client(settings: Settings) -> Any:
    from openai import OpenAI

    return OpenAI(api_key=settings.openai_api_key, timeout=settings.timeout_s)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wikipedia-fact-checker",
        description="Verify claims against live English Wikipedia with exact revision permalinks.",
    )
    parser.add_argument(
        "--claim",
        action="append",
        default=[],
        help="Claim to verify (repeatable).",
    )
    parser.add_argument(
        "--text",
        help="Paragraph, bulleted list, or numbered list of claims to verify.",
    )
    parser.add_argument(
        "--file",
        help="Path to a UTF-8 text file containing claims to verify.",
    )
    parser.add_argument(
        "--mode",
        choices=("auto", "direct", "agent"),
        default="auto",
        help="Verification mode: direct (WikiVectors only), agent (OpenAI tool loop), or auto.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Output machine-readable JSON instead of Markdown.",
    )
    parser.add_argument(
        "--max-claims",
        type=int,
        default=10,
        help="Maximum number of claims to verify (1-10).",
    )
    parser.add_argument(
        "--max-steps",
        type=int,
        default=6,
        help="Maximum tool-calling steps in agent mode (1-12).",
    )
    return parser


def _collect_claims(args: argparse.Namespace, max_claims: int) -> list[str]:
    parts: list[str] = list(args.claim or [])
    if args.text:
        parts.append(args.text)
    if args.file:
        parts.append(Path(args.file).read_text(encoding="utf-8"))
    if not parts:
        return []
    return extract_claims("\n".join(parts), max_claims=max_claims)


def main(
    argv: Sequence[str] | None = None,
    *,
    wv_client_factory: Callable[[Settings], Any] = _default_wv_client,
    openai_client_factory: Callable[[Settings], Any] = _default_openai_client,
    load_env: bool = True,
) -> int:
    if load_env:
        from dotenv import load_dotenv

        load_dotenv()

    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        settings = load_settings(max_claims=args.max_claims, max_steps=args.max_steps)
    except ValueError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    try:
        claims = _collect_claims(args, settings.max_claims)
    except OSError as exc:
        print(f"Failed to read claims file: {exc}", file=sys.stderr)
        return 1

    if not claims:
        print("Provide at least one claim via --claim, --text, or --file.", file=sys.stderr)
        return 1

    mode = args.mode
    if mode == "auto":
        mode = "agent" if settings.openai_api_key else "direct"

    wv_client = wv_client_factory(settings)
    if mode == "agent":
        if not settings.openai_api_key:
            print("OPENAI_API_KEY is required when using --mode agent.", file=sys.stderr)
            return 1
        openai_client = openai_client_factory(settings)
        checker: DirectFactChecker | AgentFactChecker = AgentFactChecker(
            wv_client=wv_client,
            openai_client=openai_client,
            model=settings.openai_model,
            max_steps=settings.max_steps,
        )
    else:
        checker = DirectFactChecker(wv_client)

    try:
        report = checker.verify(claims)
    except Exception as exc:
        print(f"Verification failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    if args.as_json:
        print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
    else:
        print(format_markdown(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
