"""Docker-bound owner command for the S5A-T08 Gemini report graph.

The command prints only redacted state metadata. Paper source content and all
provider payloads stay inside the worker/provider boundary.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from compute_worker.adapters.gemini_provider import GeminiAdapter
from compute_worker.domain.llm_lineage import InMemoryLlmCallLogRepository
from compute_worker.integration.private_artifact_store import FilesystemPrivateArtifactStore
from compute_worker.service.llm_call_logging import LlmCallLogger, LoggedReportGenerationPort
from compute_worker.service.report_state_graph import ReportStateGraph
from compute_worker.service.report_source_resolver import (
    PrivateReportSourceResolver,
    ReportSourceResolutionError,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="S5A-T08 real Gemini report graph")
    parser.add_argument("--source-ref", required=True, help="private provenance manifest reference from T06")
    parser.add_argument("--candidate-id", action="append", default=[], help="validated comparator ID present in the private manifest")
    args = parser.parse_args(argv)

    if os.getenv("S5A_EXECUTION_BOUNDARY", "").lower() != "docker":
        print("S5A-T08 status=BLOCKED reason=run through Docker with S5A_EXECUTION_BOUNDARY=docker")
        return 2
    try:
        source = PrivateReportSourceResolver(FilesystemPrivateArtifactStore.from_environment()).resolve(
            args.source_ref, candidate_ids=args.candidate_id
        )
    except ReportSourceResolutionError:
        print("S5A-T08 status=FAIL reason=private source manifest could not be resolved")
        return 1
    lineage_repository = InMemoryLlmCallLogRepository()
    lineage_logger = LlmCallLogger(lineage_repository)
    provider = LoggedReportGenerationPort(
        GeminiAdapter(),
        lineage_logger,
        provider_name="gemini",
    )
    result = asyncio.run(
        ReportStateGraph(
            provider,
            validation_recorder=lineage_logger.record_validation,
            reconciliation_recorder=lineage_logger.reconcile_if_unknown,
        ).execute(
            run_id=uuid4(),
            job_id=uuid4(),
            tenant_id=uuid4(),
            user_id=uuid4(),
            attempt=1,
            source=source,
            candidate_ids=args.candidate_id,
            deadline_at=datetime.now(timezone.utc) + timedelta(minutes=30),
        )
    )
    print(f"S5A-T08 status={result.status} calls={result.call_count}")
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
    return 0 if result.status == "SUCCEEDED" else 1


if __name__ == "__main__":
    sys.exit(main())
