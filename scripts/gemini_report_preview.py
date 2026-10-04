"""Docker-bound owner command for the S5A-T08 Gemini report graph.

The command prints only redacted state metadata. Paper source content and all
provider payloads stay inside the worker/provider boundary.
"""

from __future__ import annotations

import argparse
import asyncio
from dataclasses import dataclass
import os
import sys
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from compute_worker.adapters.gemini_provider import GeminiAdapter
from compute_worker.domain.llm_lineage import FilesystemLlmCallLogRepository
from compute_worker.integration.private_artifact_store import FilesystemPrivateArtifactStore
from compute_worker.integration.filesystem_checkpoint_store import FilesystemCheckpointStore
from compute_worker.service.llm_call_logging import LlmCallLogger, LoggedReportGenerationPort
from compute_worker.service.local_report_persistence import (
    LocalReportOutcomeWriter,
    LocalReportPersistenceError,
)
from compute_worker.service.report_state_graph import ReportStateGraph
from compute_worker.service.report_source_resolver import (
    PrivateReportSourceResolver,
    ReportSourceResolutionError,
)
from compute_worker.service.local_report_persistence import LocalReportPublication


@dataclass(frozen=True)
class ReportExecution:
    """Structured T08/T10 result reused by the single-command owner flow."""

    result: object
    publication: LocalReportPublication
    checkpoint_ref: str | None
    run_id: object
    job_id: object


async def execute_report(source_ref: str, candidate_ids: tuple[str, ...] = ()) -> ReportExecution:
    """Run the existing T08 graph and T10 publication boundary once.

    This callable keeps provider and persistence wiring in the existing T08
    boundary so the T11 orchestrator only coordinates stages and presentation.
    """

    private_artifact_store = FilesystemPrivateArtifactStore.from_environment()
    source = PrivateReportSourceResolver(private_artifact_store).resolve(
        source_ref, candidate_ids=candidate_ids
    )
    lineage_repository = FilesystemLlmCallLogRepository.from_environment()
    lineage_logger = LlmCallLogger(lineage_repository)
    checkpoint_store = FilesystemCheckpointStore(
        os.getenv("S5A_PRIVATE_ARTIFACT_DIR", "/app/private-artifacts"),
        private_artifact_store,
    )
    latest_checkpoint_ref: dict[str, str] = {}

    async def checkpoint_recorder(state) -> None:
        latest_checkpoint_ref["ref"] = await checkpoint_store.save(state)

    provider = LoggedReportGenerationPort(
        GeminiAdapter(),
        lineage_logger,
        provider_name="gemini",
    )
    run_id = uuid4()
    job_id = uuid4()
    tenant_id = uuid4()
    user_id = uuid4()
    result = await ReportStateGraph(
        provider,
        validation_recorder=lineage_logger.record_validation,
        reconciliation_recorder=lineage_logger.reconcile_if_unknown,
        checkpoint_recorder=checkpoint_recorder,
        private_artifact_store=private_artifact_store,
    ).execute(
        run_id=run_id,
        job_id=job_id,
        tenant_id=tenant_id,
        user_id=user_id,
        attempt=1,
        source=source,
        candidate_ids=candidate_ids,
        deadline_at=datetime.now(timezone.utc) + timedelta(minutes=30),
        source_ref=source_ref,
    )
    try:
        publication = LocalReportOutcomeWriter(private_artifact_store).persist(
            result=result,
            source=source,
            run_id=run_id,
            job_id=job_id,
            tenant_id=tenant_id,
            user_id=user_id,
        )
    except LocalReportPersistenceError:
        raise
    return ReportExecution(
        result=result,
        publication=publication,
        checkpoint_ref=latest_checkpoint_ref.get("ref"),
        run_id=run_id,
        job_id=job_id,
    )


def render_report_execution(execution: ReportExecution) -> None:
    """Render the existing safe T08/T10 terminal evidence."""

    result = execution.result
    print(
        f"S5A-T08 status={result.status} calls={result.call_count} "
        f"checkpoint_ref={execution.checkpoint_ref or '-'}"
    )
    for event in result.events:
        print(
            f"state={event.state} prompt={event.prompt_id} version={event.prompt_version} "
            f"input={event.input_visibility} output={event.output_visibility} "
            f"schema={event.schema_id} schema_valid={event.schema_valid} "
            f"calls={event.call_count} latency_ms={event.latency_ms} "
            f"validation={event.validation_status} evidence_count={len(event.evidence_refs)} "
            f"retry={event.retry_number} findings={','.join(event.validation_finding_codes) or '-'} "
            f"next={event.next_action}"
        )
    if result.failure_code:
        print(f"failure_code={result.failure_code} next_action=inspect_provider_or_schema_status")
    publication = execution.publication
    print(
        f"S5A-T10 status={publication.status} job_id={publication.job_id} run_id={publication.run_id} "
        f"status_ref={publication.status_ref} report_ref={publication.report_ref or '-'} "
        f"report_hash={publication.report_hash or '-'} signal_ref={publication.signal_ref or '-'} "
        f"signal_hash={publication.signal_hash or '-'} notification_ref={publication.notification_ref or '-'} "
        f"notification_id={publication.notification_id or '-'} "
        f"notification_event={publication.notification_event or '-'} failure_code={publication.failure_code or '-'}"
    )
    if publication.report_ref and result.report is not None:
        print("S5A-T10 report_markdown_start")
        print(result.report.markdown_content)
        print("S5A-T10 report_markdown_end")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="S5A-T08 real Gemini report graph")
    parser.add_argument("--source-ref", required=True, help="private provenance manifest reference from T06")
    parser.add_argument("--candidate-id", action="append", default=[], help="validated comparator ID present in the private manifest")
    args = parser.parse_args(argv)

    if os.getenv("S5A_EXECUTION_BOUNDARY", "").lower() != "docker":
        print("S5A-T08 status=BLOCKED reason=run through Docker with S5A_EXECUTION_BOUNDARY=docker")
        return 2
    try:
        execution = asyncio.run(
            execute_report(args.source_ref, tuple(args.candidate_id))
        )
    except ReportSourceResolutionError:
        print("S5A-T08 status=FAIL reason=private source manifest could not be resolved")
        return 1
    except LocalReportPersistenceError:
        print("S5A-T10 status=FAIL reason=local outcome persistence rejected")
        return 1
    render_report_execution(execution)
    return 0 if execution.result.status == "SUCCEEDED" else 1


if __name__ == "__main__":
    sys.exit(main())
