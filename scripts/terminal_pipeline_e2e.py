"""Single-command Docker-bound owner flow.

This module coordinates the existing T05 selection, T06 source acquisition,
and T08/T10 report publication boundaries. Provider calls remain in those
adapters/services; this file owns only owner interaction, stage transitions,
and safe terminal presentation.
"""

from __future__ import annotations

import argparse
import asyncio
from dataclasses import dataclass
from datetime import datetime
import os
import sys

import terminal_paper_selection as t05
import gemini_report_preview as t08
from compute_worker.domain.arxiv import ArxivFetchInput, ArxivError
from compute_worker.domain.arxiv_policy import ALLOWED_CATEGORIES, ArxivPolicyError
from compute_worker.domain.terminal_selection import (
    TerminalSelectionSession,
    parse_selection_command,
)
from compute_worker.integration.arxiv_adapter import ArxivLiveAdapter
from compute_worker.integration.filesystem_checkpoint_store import FilesystemCheckpointStore
from compute_worker.integration.private_artifact_store import FilesystemPrivateArtifactStore
from compute_worker.service.report_checkpoint_control import (
    CheckpointControlError,
    CheckpointControlService,
    ConfirmationRequiredError,
)
from compute_worker.presentation.arxiv_terminal import (
    render_selected_translation,
    render_translation,
)


COMMANDS = "1-10 | refresh | change-category [key] | retranslate | quit"
CONTROL_COMMANDS = "show-prompt | show-input | show-output | resume | rerun-state <state> | quit"


@dataclass(frozen=True)
class SelectedPaper:
    """Selected T05 item plus the active provenance-safe batch."""

    item: object
    session: TerminalSelectionSession


def _phase(number: str, name: str, status: str, detail: str = "") -> None:
    """Render one stable owner-facing phase line."""

    suffix = f" detail={detail}" if detail else ""
    print(f"S5A-E2E phase={number} name={name} status={status}{suffix}")


def _ask(prompt: str, *, default: str | None = None) -> str:
    """Read one owner value without accepting secret-like input fields."""

    suffix = f" [{default}]" if default else ""
    value = input(f"S5A-E2E> {prompt}{suffix}: ").strip()
    return value or (default or "")


def _owner_args(args: argparse.Namespace) -> argparse.Namespace:
    """Resolve CLI values or clear interactive prompts for owner intent."""

    category = (args.category or _ask(
        "Kategori (ai, machine-learning, nlp, computer-vision, information-retrieval, statistical-ml)"
    )).strip().lower()
    if category not in ALLOWED_CATEGORIES:
        raise ArxivPolicyError(f"category tidak valid: {category}")

    keywords = list(args.keywords or [])
    if not keywords:
        raw_keywords = _ask("Keyword topik, pisahkan dengan koma")
        keywords = [item.strip() for item in raw_keywords.split(",") if item.strip()]
    if not keywords:
        raise ArxivPolicyError("keyword topik wajib diisi")

    date_from = args.date_from
    if date_from is None:
        date_from = _ask("Mulai tanggal UTC ISO-8601, kosongkan untuk tanpa batas") or None
    date_to = args.date_to
    if date_to is None:
        date_to = _ask("Sampai tanggal UTC ISO-8601, kosongkan untuk tanpa batas") or None
    return argparse.Namespace(
        category=category,
        keywords=keywords,
        variant=args.variant,
        date_from=date_from,
        date_to=date_to,
    )


def _require_owner_gate() -> None:
    """Fail closed unless the owner path is explicitly Docker/live enabled."""

    if os.getenv("TERMINAL_EXECUTION_BOUNDARY", "").strip().lower() != "docker":
        raise RuntimeError("docker_execution_boundary_required")
    required = (
        ("TERMINAL_LIVE_ARXIV_APPROVED", "Arxiv"),
        ("TERMINAL_LIVE_TRANSLATOR_APPROVED", "Translator"),
        ("TERMINAL_LIVE_GEMINI_APPROVED", "Gemini"),
    )
    missing = [name for name, label in required if os.getenv(name, "").strip().lower() != "yes"]
    if missing:
        raise RuntimeError("explicit_live_opt_in_required:" + ",".join(missing))


async def _select_paper(args: argparse.Namespace) -> SelectedPaper | None:
    """Run the existing T05 retrieval/translation/session boundary."""

    translator = t05.adapter_from_environment()
    plan = t05._build_plan(args, category=args.category)
    output, translation = await t05._retrieve_and_translate(plan, translator)
    session = TerminalSelectionSession(plan, output, translation)
    print(render_translation(session.translation, mode="initial"))
    print(f"S5A-E2E> Pilih nomor paper atau command: {COMMANDS}")

    while True:
        raw_command = input("S5A-E2E select> ").strip()
        command = parse_selection_command(raw_command)
        if command.kind == "invalid":
            print(f"S5A-E2E input=INVALID reason={command.reason}")
            continue
        if command.kind == "quit":
            print("S5A-E2E status=QUIT stage=selection")
            return None
        if command.kind == "select":
            try:
                item = session.select(command.value)  # type: ignore[arg-type]
            except ValueError as exc:
                print(f"S5A-E2E input=INVALID reason={exc}")
                continue
            if session.translation.translated_count != 10:
                print("S5A-E2E selection=BLOCKED reason=all_10_translations_required")
                continue
            print(render_selected_translation(item, index=session.selected_index or 0))
            print(f"S5A-E2E selected arxiv_id={item.arxiv_id} revision={item.revision}")
            return SelectedPaper(item=item, session=session)
        if command.kind == "retranslate":
            try:
                session.replace_translation(await translator.translate_batch(session.translation.items))
            except t05.TranslationError as exc:
                status = "translation_pending" if exc.category in {"timeout", "upstream_error"} else "translation_unavailable"
                session.replace_translation(
                    t05.degraded_translation_result(
                        session.translation.items, category=exc.category, status=status
                    )
                )
            print(render_translation(session.translation, mode="retranslate"))
            continue

        category = command.value
        if command.kind == "change-category" and category is None:
            category = _ask(f"Kategori baru ({', '.join(ALLOWED_CATEGORIES)})").lower()
        try:
            next_category = session.plan.category_key if command.kind == "refresh" else str(category)
            next_plan = t05._build_plan(args, category=next_category)
            next_output, next_translation = await t05._retrieve_and_translate(next_plan, translator)
            session.replace_batch(next_plan, next_output, next_translation)
            print(render_translation(session.translation, mode="refresh"))
        except (ArxivPolicyError, ValueError) as exc:
            print(f"S5A-E2E input=INVALID reason={exc}")


async def _acquire_source(selected: SelectedPaper):
    """Acquire T06 source artifacts into the shared private Docker volume."""

    item = selected.item
    artifact = await ArxivLiveAdapter().fetch_arxiv(
        ArxivFetchInput(
            arxiv_id=item.arxiv_id,
            revision=item.revision,
            expected_content="full_text",
        )
    )
    if not artifact.report_ready or not artifact.provenance_ref:
        raise ArxivError("selected source is not report-ready")
    print(
        f"S5A-T06 status=READY arxiv_id={artifact.arxiv_id} revision={artifact.revision} "
        f"report_ready=true provenance_ref={artifact.provenance_ref} "
        f"source_hash={artifact.source_hash} text_hash={artifact.text_hash}"
    )
    return artifact


async def _control_loop(checkpoint_ref: str | None) -> None:
    """Expose safe checkpoint controls after report execution."""

    if not checkpoint_ref:
        print("S5A-E2E controls=unavailable reason=no_checkpoint_reference")
        return
    artifact_store = FilesystemPrivateArtifactStore.from_environment()
    checkpoint_store = FilesystemCheckpointStore(
        os.getenv("PRIVATE_ARTIFACT_DIR", "/app/private-artifacts"),
        artifact_store,
    )
    service = CheckpointControlService(checkpoint_store)
    while True:
        raw = input(f"S5A-E2E control> {CONTROL_COMMANDS}: ").strip()
        if raw == "quit" or not raw:
            return
        if raw in {"show-prompt", "show-input", "show-output"}:
            try:
                metadata = await service.show(checkpoint_ref, raw)
            except CheckpointControlError as exc:
                print(f"S5A-E2E control=FAIL reason={exc}")
                continue
            if raw == "show-prompt":
                fields = ("prompt_id", "prompt_version", "prompt_hash", "schema_id", "schema_version", "model_version")
            elif raw == "show-input":
                fields = ("input_ref", "input_hash")
            else:
                fields = ("output_ref", "output_hash", "validation_status")
            print("S5A-E2E control=" + raw + " " + " ".join(f"{field}={metadata.get(field) or '-'}" for field in fields))
            continue
        if raw == "resume":
            try:
                plan = await service.resume(checkpoint_ref)
                print(
                    f"S5A-E2E control=resume status={plan.status} current_node={plan.current_node} "
                    f"next_node={plan.next_node or '-'} checkpoint_ref={plan.checkpoint_ref}"
                )
            except CheckpointControlError as exc:
                print(f"S5A-E2E control=FAIL reason={exc}")
            continue
        if raw.startswith("rerun-state "):
            state_name = raw.removeprefix("rerun-state ").strip()
            confirmation = _ask(f"Konfirmasi rerun state {state_name}? ketik YES")
            if confirmation != "YES":
                print("S5A-E2E control=rerun-state status=CANCELLED")
                continue
            try:
                plan = await service.rerun_state(checkpoint_ref, state_name, confirmed=True)
                print(
                    f"S5A-E2E control=rerun-state status={plan.status} state={state_name} "
                    f"checkpoint_ref={plan.checkpoint_ref} parent_run_id={plan.parent_run_id or '-'}"
                )
            except (CheckpointControlError, ConfirmationRequiredError) as exc:
                print(f"S5A-E2E control=FAIL reason={exc}")
            continue
        print("S5A-E2E control=INVALID reason=gunakan command yang tertera")


async def run_e2e(args: argparse.Namespace) -> int:
    """Run the complete owner-visible flow and return a shell status."""

    try:
        _require_owner_gate()
        owner_args = _owner_args(args)
    except (RuntimeError, ArxivPolicyError, ValueError) as exc:
        print(f"S5A-E2E status=BLOCKED reason={exc}")
        return 2

    print("S5A-E2E status=RUNNING boundary=docker providers=arxiv,azure_translator,gemini")
    _phase("1/6", "readiness", "PASS", "live opt-ins and Docker boundary accepted")
    _phase("2/6", "arxiv_and_translation", "RUNNING", f"category={owner_args.category}")
    try:
        selected = await _select_paper(owner_args)
    except Exception as exc:
        print(f"S5A-E2E status=FAIL stage=arxiv_and_translation reason={type(exc).__name__}")
        return 1
    if selected is None:
        return 0
    _phase("2/6", "arxiv_and_translation", "PASS", "10 translated abstracts shown")
    _phase("3/6", "paper_selection", "PASS", f"arxiv_id={selected.item.arxiv_id}")

    _phase("4/6", "source_acquisition", "RUNNING")
    try:
        source = await _acquire_source(selected)
    except Exception as exc:
        print(f"S5A-E2E status=FAIL stage=source_acquisition reason={type(exc).__name__}")
        return 1
    _phase("4/6", "source_acquisition", "PASS", "private source is report-ready")

    _phase("5/6", "gemini_report", "RUNNING", "state graph and local publication")
    try:
        execution = await t08.execute_report(source.provenance_ref)
        t08.render_report_execution(execution)
    except t08.ReportSourceResolutionError:
        print("S5A-E2E status=FAIL stage=gemini_report reason=private_source_unresolved")
        return 1
    except t08.LocalReportPersistenceError:
        print("S5A-E2E status=FAIL stage=local_publication reason=persistence_rejected")
        return 1
    _phase("5/6", "gemini_report", execution.result.status)
    await _control_loop(execution.checkpoint_ref)

    final_status = "PASS" if execution.result.status == "SUCCEEDED" and execution.publication.status == "SUCCEEDED" else "FAIL"
    _phase("6/6", "delivery", final_status, "report, signal, status, notification")
    print(f"S5A-E2E status={'SUCCEEDED' if final_status == 'PASS' else 'FAILED'}")
    return 0 if final_status == "PASS" else 1


def main(argv: list[str] | None = None) -> int:
    """Parse optional owner inputs and start the Docker-bound flow."""

    parser = argparse.ArgumentParser(description="Sprint 5A single-command owner E2E")
    parser.add_argument("--category", choices=tuple(ALLOWED_CATEGORIES))
    parser.add_argument("--keywords", action="append", help="Keyword phrase; may be repeated or comma-separated")
    parser.add_argument("--variant", choices=("broad", "narrow"), default="broad")
    parser.add_argument("--date-from")
    parser.add_argument("--date-to")
    return asyncio.run(run_e2e(parser.parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
