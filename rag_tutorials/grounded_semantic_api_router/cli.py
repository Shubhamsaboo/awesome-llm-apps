"""CLI entrypoint for Grounded Semantic API Router."""

from __future__ import annotations

import argparse
import json

from dotenv import load_dotenv

from catalog import DEFAULT_API_CATALOG, RouteDecision
from extractor import build_llm_extractor, extract_parameters
from router import SemanticApiRouter, build_embedding_backend


def route_request(query: str, mode: str = "offline") -> RouteDecision:
    """Run Stage 1 routing and Stage 2 grounded extraction for a single query."""
    embedder = build_embedding_backend(mode)
    router = SemanticApiRouter(DEFAULT_API_CATALOG, embedder=embedder)
    template, candidates, abstained = router.route(query)
    if abstained or template is None:
        return RouteDecision(query=query, candidates=candidates, abstained=True)

    llm_fn = build_llm_extractor(mode)
    extraction = extract_parameters(query, template, llm_extractor=llm_fn)
    return RouteDecision(
        query=query,
        selected_template=template,
        candidates=candidates,
        abstained=False,
        extraction=extraction,
    )


def main() -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Route a plain-English request to a REST endpoint.")
    parser.add_argument("query", help="Natural-language API request")
    parser.add_argument(
        "--mode",
        choices=("offline", "ollama", "openai"),
        default="offline",
        help="Embedding + extraction mode (default: offline)",
    )
    args = parser.parse_args()

    decision = route_request(args.query, mode=args.mode)
    print(json.dumps(decision.model_dump(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
