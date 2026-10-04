"""Docker-bound interactive paper selection loop.

The loop starts from the T02/T03/T04 owner boundaries, keeps a ten-paper
provenance-safe batch, and performs provider calls only for explicit refresh,
category change, or retranslate commands. It never prints credentials or raw
provider payloads.
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime
import os
import sys

from compute_worker.domain.arxiv_policy import ArxivPolicyError, ArxivSearchPlan, build_search_plan, execute_search
from compute_worker.domain.terminal_selection import (
    SelectionCommand,
    TerminalSelectionSession,
    parse_selection_command,
)
from compute_worker.domain.translation import (
    TranslationBatchResult,
    TranslationError,
    degraded_translation_result,
    translation_item_from_candidate,
)
from compute_worker.integration.arxiv_adapter import ArxivLiveAdapter
from compute_worker.integration.azure_translator_adapter import adapter_from_environment
from compute_worker.presentation.arxiv_terminal import render_policy, render_selected_translation, render_translation


ALLOWED_CATEGORIES = ("ai", "machine-learning", "nlp", "computer-vision", "information-retrieval", "statistical-ml")
COMMAND_PROMPT = "S5A-T05> Masukkan nomor paper (1-10), refresh, change-category, retranslate, atau quit: "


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


def _build_plan(args: argparse.Namespace, *, category: str) -> ArxivSearchPlan:
    """Build one canonical ten-paper plan for the current owner intent."""

    return build_search_plan(
        category_key=category,
        keyword_variant=args.variant,
        keywords=_parse_keywords(args.keywords),
        limit=10,
        date_from=_parse_datetime(args.date_from),
        date_to=_parse_datetime(args.date_to),
    )


async def _retrieve_and_translate(plan: ArxivSearchPlan, translator) -> tuple[object, TranslationBatchResult]:
    """Run one explicit retrieval/translation cycle with safe degradation."""

    output = await execute_search(ArxivLiveAdapter(), plan)
    if len(output.candidates) != 10:
        raise ValueError(f"expected 10 Arxiv candidates got {len(output.candidates)}")
    items = [translation_item_from_candidate(candidate) for candidate in output.candidates]
    try:
        result = await translator.translate_batch(items)
    except TranslationError as exc:
        status = "translation_pending" if exc.category in {"timeout", "upstream_error"} else "translation_unavailable"
        result = degraded_translation_result(items, category=exc.category, status=status)
    return output, result


def _render_batch(session: TerminalSelectionSession, *, mode: str) -> None:
    """Render current policy and batch using only redacted presentation data."""

    print(render_policy(session.plan))
    print(render_translation(session.translation, mode=mode))
    print("Commands:")
    print("  1-10            pilih paper dan tampilkan detail abstraknya")
    print("  refresh         ambil ulang 10 paper untuk kategori saat ini")
    print("  change-category ganti kategori lalu ambil 10 paper baru")
    print("  retranslate     terjemahkan ulang 10 paper yang sedang tampil")
    print("  quit            keluar dari sesi")


async def _run(args: argparse.Namespace) -> int:
    """Run the interactive owner loop until selection, quit, or EOF."""

    if os.getenv("TERMINAL_LIVE_ARXIV_APPROVED", "").strip().lower() != "yes":
        print("S5A-T05 status=BLOCKED reason=explicit live Arxiv opt-in is required")
        return 2
    if os.getenv("TERMINAL_LIVE_TRANSLATOR_APPROVED", "").strip().lower() != "yes":
        print("S5A-T05 status=BLOCKED reason=explicit live Translator opt-in is required")
        return 2

    translator = adapter_from_environment()
    try:
        plan = _build_plan(args, category=args.category)
        output, translation = await _retrieve_and_translate(plan, translator)
        session = TerminalSelectionSession(plan, output, translation)
    except ArxivPolicyError as exc:
        print(f"S5A-T05 status=BLOCKED reason={exc}")
        return 2
    except Exception as exc:
        print(f"S5A-T05 status=FAIL reason={type(exc).__name__}")
        return 1

    _render_batch(session, mode="initial")
    while True:
        try:
            raw_command = input(COMMAND_PROMPT)
        except EOFError:
            print("S5A-T05 status=QUIT reason=eof")
            return 0
        command = parse_selection_command(raw_command)
        if command.kind == "invalid":
            print(f"S5A-T05 input=INVALID reason={command.reason}")
            continue
        if command.kind == "quit":
            print("S5A-T05 status=QUIT")
            return 0
        if command.kind == "select":
            try:
                item = session.select(command.value)  # type: ignore[arg-type]
            except ValueError as exc:
                print(f"S5A-T05 input=INVALID reason={exc}")
                continue
            print(render_selected_translation(item, index=session.selected_index or 0))
            continue
        if command.kind == "retranslate":
            try:
                result = await translator.translate_batch(session.translation.items)
                session.replace_translation(result)
            except TranslationError as exc:
                status = "translation_pending" if exc.category in {"timeout", "upstream_error"} else "translation_unavailable"
                session.replace_translation(
                    degraded_translation_result(session.translation.items, category=exc.category, status=status)
                )
            print(render_translation(session.translation, mode="retranslate"))
            continue

        category = command.value
        if command.kind == "change-category" and category is None:
            category = input(
                f"S5A-T05> Masukkan category key ({', '.join(ALLOWED_CATEGORIES)}): "
            ).strip().lower()
        try:
            next_category = session.plan.category_key if command.kind == "refresh" else str(category)
            next_plan = _build_plan(args, category=next_category)
            next_output, next_translation = await _retrieve_and_translate(next_plan, translator)
            session.replace_batch(next_plan, next_output, next_translation)
            _render_batch(session, mode="refresh" if command.kind == "refresh" else "initial")
        except ArxivPolicyError as exc:
            print(f"S5A-T05 input=INVALID reason={exc}")
        except Exception as exc:
            print(f"S5A-T05 status=FAIL reason={type(exc).__name__}")


def main(argv: list[str] | None = None) -> int:
    """Parse owner input and run the Docker-bound selection loop."""

    parser = argparse.ArgumentParser(description="Sprint 5A terminal paper selection loop")
    parser.add_argument("--category", required=True, choices=ALLOWED_CATEGORIES)
    parser.add_argument("--keywords", action="append", required=True)
    parser.add_argument("--variant", choices=("broad", "narrow"), default="broad")
    parser.add_argument("--date-from")
    parser.add_argument("--date-to")
    return asyncio.run(_run(parser.parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
