"""Docker-bound owner command for ten live Azure translations.

The command retrieves real Arxiv candidates through T03, sends only their
English abstracts to Azure Translator, and prints translated presentation
text plus redacted evidence. It requires two explicit live-provider opt-ins.
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime
import os
import sys

from compute_worker.domain.arxiv_policy import ArxivPolicyError, build_search_plan, execute_search
from compute_worker.domain.translation import (
    TranslationError,
    degraded_translation_result,
    translation_item_from_candidate,
)
from compute_worker.integration.arxiv_adapter import ArxivLiveAdapter
from compute_worker.integration.azure_translator_adapter import adapter_from_environment
from compute_worker.presentation.arxiv_terminal import render_policy, render_translation


def _parse_keywords(raw_keywords: list[str]) -> list[str]:
    """Accept repeated CLI values while preserving T02 keyword policy."""

    return [keyword for item in raw_keywords for keyword in item.split(",")]


def _parse_datetime(raw_value: str | None) -> datetime | None:
    """Parse an owner-supplied timezone-aware ISO-8601 date-time."""

    if raw_value is None:
        return None
    parsed = datetime.fromisoformat(raw_value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("date values must include a timezone")
    return parsed


async def _run(args: argparse.Namespace) -> int:
    """Retrieve exactly ten real candidates and translate their abstracts."""

    if os.getenv("TERMINAL_LIVE_ARXIV_APPROVED", "").strip().lower() != "yes":
        print("S5A-T04 status=BLOCKED reason=explicit live Arxiv opt-in is required")
        return 2
    if os.getenv("TERMINAL_LIVE_TRANSLATOR_APPROVED", "").strip().lower() != "yes":
        print("S5A-T04 status=BLOCKED reason=explicit live Translator opt-in is required")
        return 2

    try:
        plan = build_search_plan(
            category_key=args.category,
            keyword_variant=args.variant,
            keywords=_parse_keywords(args.keywords),
            limit=10,
            date_from=_parse_datetime(args.date_from),
            date_to=_parse_datetime(args.date_to),
        )
        output = await execute_search(ArxivLiveAdapter(), plan)
        if len(output.candidates) != 10:
            print(f"S5A-T04 status=PARTIAL reason=expected 10 Arxiv candidates got {len(output.candidates)}")
            return 1
        items = [translation_item_from_candidate(candidate) for candidate in output.candidates]
        result = await adapter_from_environment().translate_batch(items)
    except ArxivPolicyError as exc:
        print(f"S5A-T04 status=BLOCKED reason={exc}")
        return 2
    except TranslationError as exc:
        fallback_status = "translation_pending" if exc.category in {"timeout", "upstream_error"} else "translation_unavailable"
        fallback = degraded_translation_result(items, category=exc.category, status=fallback_status)
        print(render_policy(plan))
        print(f"S5A-T04 status=DEGRADED reason={exc.category}")
        print(render_translation(fallback, mode="retranslate" if args.retranslate else "initial"))
        return 1
    except Exception as exc:
        print(f"S5A-T04 status=FAIL reason={type(exc).__name__}")
        return 1

    print(render_policy(plan))
    print(render_translation(result, mode="retranslate" if args.retranslate else "initial"))
    return 0 if result.translated_count == 10 else 1


def main(argv: list[str] | None = None) -> int:
    """Parse explicit owner input and run the bounded translation path."""

    parser = argparse.ArgumentParser(description="Sprint 5A Azure translation batch")
    parser.add_argument("--category", required=True, choices=("ai", "machine-learning", "nlp", "computer-vision", "information-retrieval", "statistical-ml"))
    parser.add_argument("--keywords", action="append", required=True, help="Keyword phrase; may be repeated or comma-separated")
    parser.add_argument("--variant", choices=("broad", "narrow"), default="broad")
    parser.add_argument("--date-from", help="Optional ISO-8601 UTC window start")
    parser.add_argument("--date-to", help="Optional ISO-8601 UTC window end")
    parser.add_argument("--retranslate", action="store_true", help="Mark this same-batch operation as retranslate")
    return asyncio.run(_run(parser.parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
