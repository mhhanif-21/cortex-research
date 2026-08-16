"""Readable owner-facing rendering for the S5A-T03 Arxiv command.

The renderer changes presentation only. It does not alter the policy, provider
request, candidate count, or error/exit semantics. Long query and metadata
values are wrapped with stable indentation so WSL terminals remain readable.
"""

from __future__ import annotations

from textwrap import wrap

from compute_worker.domain.arxiv import SearchOutput
from compute_worker.domain.arxiv_policy import ArxivSearchPlan
from compute_worker.domain.translation import TranslationBatchItem, TranslationBatchResult


DISPLAY_WIDTH = 96
FIELD_INDENT = "     "


def _field(
    label: str,
    value: object,
    *,
    initial_indent: str = "",
    subsequent_indent: str = FIELD_INDENT,
) -> list[str]:
    """Format one labeled value and wrap long metadata consistently."""

    text = f"{label:<12}: {value}"
    return wrap(
        text,
        width=DISPLAY_WIDTH,
        initial_indent=initial_indent,
        subsequent_indent=subsequent_indent,
        break_long_words=False,
        break_on_hyphens=False,
    ) or [f"{label:<12}: "]


def render_policy(plan: ArxivSearchPlan) -> str:
    """Render the exact T02 policy before the provider request."""

    lines = [
        "S5A-ARXIV RETRIEVAL",
        "===================",
        *_field("Policy", plan.policy_version),
        *_field("Category", f"{plan.category_key} ({plan.arxiv_category})"),
        *_field("Date window", f"{plan.date_from.isoformat()} -> {plan.date_to.isoformat()}"),
        *_field("Sort", f"{plan.sort_by} {plan.sort_order}"),
        *_field("Limit", plan.limit),
        "Query       :",
    ]
    lines.extend(
        wrap(
            plan.query,
            width=DISPLAY_WIDTH - len(FIELD_INDENT),
            initial_indent=FIELD_INDENT,
            subsequent_indent=FIELD_INDENT,
            break_long_words=False,
            break_on_hyphens=False,
        )
    )
    lines.extend(_field("Query hash", plan.query_hash))
    return "\n".join(lines)


def render_retrieval(plan: ArxivSearchPlan, output: SearchOutput) -> str:
    """Render retrieval status and candidates with stable numbered blocks."""

    status = "PASS" if len(output.candidates) == plan.limit else "PARTIAL"
    lines = [
        "",
        f"S5A-ARXIV status={status}",
        *_field("Candidates", len(output.candidates)),
        *_field("Query hash", output.query_hash),
        "",
    ]
    for index, candidate in enumerate(output.candidates, start=1):
        title_lines = wrap(
            candidate.title,
            width=DISPLAY_WIDTH - 6,
            break_long_words=False,
            break_on_hyphens=False,
        ) or ["(untitled)"]
        lines.append(f"[{index:02d}] {title_lines[0]}")
        lines.extend(f"     {line}" for line in title_lines[1:])
        candidate_field = {"initial_indent": FIELD_INDENT, "subsequent_indent": FIELD_INDENT * 2}
        lines.extend(_field("ID", f"{candidate.arxiv_id}{candidate.revision}", **candidate_field))
        lines.extend(_field("Authors", ", ".join(candidate.authors), **candidate_field))
        lines.extend(_field("Categories", ", ".join(candidate.categories), **candidate_field))
        lines.extend(_field("Published", candidate.published_at.isoformat(), **candidate_field))
        lines.extend(_field("Source", candidate.source_url, **candidate_field))
        if index != len(output.candidates):
            lines.append("")
    return "\n".join(lines)


def render_translation(result: TranslationBatchResult, *, mode: str = "initial") -> str:
    """Render translated abstracts while keeping provider payloads redacted."""

    status = "PASS" if result.translated_count == len(result.items) else "PARTIAL"
    lines = [
        "S5A-TRANSLATION",
        "================",
        f"Status       : {status}",
        f"Mode         : {mode}",
        f"Language     : {result.source_language} -> {result.target_language}",
        f"Batch items  : {len(result.items)}",
        f"Translated   : {result.translated_count}",
        f"Unavailable  : {result.unavailable_count}",
        f"Requests     : {result.request_count}",
        f"Retries      : {result.retry_count}",
        f"Characters   : {result.total_character_count}",
        "Evidence     : raw_payload_printed=false secrets_printed=false",
        "",
    ]
    for index, item in enumerate(result.items, start=1):
        title_lines = wrap(
            item.title,
            width=DISPLAY_WIDTH - 6,
            break_long_words=False,
            break_on_hyphens=False,
        ) or ["(untitled)"]
        lines.append(f"[{index:02d}] {title_lines[0]}")
        lines.extend(f"     {line}" for line in title_lines[1:])
        lines.extend(_field("ID", f"{item.arxiv_id}{item.revision}", initial_indent=FIELD_INDENT, subsequent_indent=FIELD_INDENT * 2))
        lines.extend(_field("Status", item.status, initial_indent=FIELD_INDENT, subsequent_indent=FIELD_INDENT * 2))
        if item.abstract_id:
            lines.append("     Indonesian  :")
            lines.extend(
                wrap(
                    item.abstract_id,
                    width=DISPLAY_WIDTH - len(FIELD_INDENT),
                    initial_indent=FIELD_INDENT * 2,
                    subsequent_indent=FIELD_INDENT * 2,
                    break_long_words=False,
                    break_on_hyphens=False,
                )
            )
        else:
            lines.append("     English fallback :")
            lines.extend(
                wrap(
                    item.abstract_en,
                    width=DISPLAY_WIDTH - len(FIELD_INDENT) * 2,
                    initial_indent=FIELD_INDENT * 2,
                    subsequent_indent=FIELD_INDENT * 2,
                    break_long_words=False,
                    break_on_hyphens=False,
                )
            )
        if index != len(result.items):
            lines.append("")
    return "\n".join(lines)


def render_selected_translation(item: TranslationBatchItem, *, index: int) -> str:
    """Render one selected paper without exposing provider payloads."""

    lines = [
        "S5A-T05 SELECTION",
        "=================",
        f"Selected     : [{index:02d}] {item.title}",
        f"ID           : {item.arxiv_id}{item.revision}",
        f"Status       : {item.status}",
        "Indonesian   :" if item.abstract_id else "English      :",
    ]
    abstract = item.abstract_id or item.abstract_en
    lines.extend(
        wrap(
            abstract,
            width=DISPLAY_WIDTH - len(FIELD_INDENT),
            initial_indent=FIELD_INDENT,
            subsequent_indent=FIELD_INDENT,
            break_long_words=False,
            break_on_hyphens=False,
        )
    )
    return "\n".join(lines)
