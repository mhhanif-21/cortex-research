"""Docker-bound S5A-T03 owner command for real Arxiv retrieval.

This command is deliberately separate from the T01 readiness command. It
requires an explicit owner opt-in, prints the T02 policy before the request,
and uses ``ArxivLiveAdapter`` only; the fake adapter is never imported.
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime
import os
import sys

from compute_worker.domain.arxiv_policy import ArxivPolicyError, build_search_plan, execute_search
from compute_worker.integration.arxiv_adapter import ArxivLiveAdapter
from compute_worker.presentation.arxiv_terminal import render_policy, render_retrieval


def _parse_keywords(raw_keywords: list[str]) -> list[str]:
    """Accept repeated CLI values while keeping keyword policy deterministic."""

    return [keyword for item in raw_keywords for keyword in item.split(",")]


def _parse_datetime(raw_value: str | None) -> datetime | None:
    """Parse an owner-supplied timezone-aware ISO-8601 date-time."""

    if raw_value is None:
        return None
    parsed = datetime.fromisoformat(raw_value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("date values must include a timezone")
    return parsed


async def _retrieve(args: argparse.Namespace) -> int:
    """Build the accepted policy, fetch live candidates, and render owner output."""

    if os.getenv("S5A_LIVE_ARXIV_APPROVED", "").strip().lower() != "yes":
        print("S5A-ARXIV status=BLOCKED reason=explicit live Arxiv opt-in is required")
        return 2

    try:
        plan = build_search_plan(
            category_key=args.category,
            keyword_variant=args.variant,
            keywords=_parse_keywords(args.keywords),
            limit=args.limit,
            date_from=_parse_datetime(args.date_from),
            date_to=_parse_datetime(args.date_to),
        )
        print(render_policy(plan))
        output = await execute_search(ArxivLiveAdapter(), plan)
    except ArxivPolicyError as exc:
        print(f"S5A-ARXIV status=BLOCKED reason={exc}")
        return 2
    except Exception as exc:
        print(f"S5A-ARXIV status=FAIL reason={type(exc).__name__}")
        return 1

    print(render_retrieval(plan, output))
    return 0 if output.candidates else 1


def main(argv: list[str] | None = None) -> int:
    """Parse owner input and run the explicit live retrieval command."""

    parser = argparse.ArgumentParser(description="Sprint 5A live Arxiv retrieval")
    parser.add_argument("--category", required=True, choices=("ai", "machine-learning", "nlp", "computer-vision", "information-retrieval", "statistical-ml"))
    parser.add_argument("--keywords", action="append", required=True, help="Keyword phrase; may be repeated or comma-separated")
    parser.add_argument("--variant", choices=("broad", "narrow"), default="broad")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--date-from", help="Optional ISO-8601 UTC window start")
    parser.add_argument("--date-to", help="Optional ISO-8601 UTC window end")
    return asyncio.run(_retrieve(parser.parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
