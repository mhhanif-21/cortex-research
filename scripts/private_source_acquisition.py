"""Docker-bound selected-paper source acquisition command.

The command fetches one real Arxiv revision, hashes the canonical PDF, and
extracts bounded full text. It prints only redacted acquisition status and
provenance metadata; PDF bytes, raw provider payloads, and credentials never
appear in owner output.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys

from compute_worker.domain.arxiv import ArxivFetchInput, ArxivError
from compute_worker.integration.arxiv_adapter import ArxivLiveAdapter


def _blocked(reason: str) -> int:
    """Print one safe blocked result without exposing provider details."""

    print(f"S5A-T06 status=BLOCKED reason={reason}")
    print("metadata: BLOCKED")
    print("pdf: BLOCKED")
    print("text: BLOCKED")
    print("source_hash: unavailable")
    print("report_ready: false")
    return 2


async def _run(args: argparse.Namespace) -> int:
    """Acquire and render one selected paper source."""

    if os.getenv("TERMINAL_EXECUTION_BOUNDARY", "").strip().lower() != "docker":
        return _blocked("docker_execution_boundary_required")
    if os.getenv("TERMINAL_LIVE_ARXIV_APPROVED", "").strip().lower() != "yes":
        return _blocked("explicit_live_arxiv_opt_in_required")

    try:
        artifact = await ArxivLiveAdapter().fetch_arxiv(
            ArxivFetchInput(
                arxiv_id=args.arxiv_id,
                revision=args.revision,
                expected_content="full_text",
            )
        )
    except ArxivError as exc:
        return _blocked(type(exc).__name__)

    print("S5A-T06 status=READY")
    print("metadata: OK")
    print("pdf: OK")
    print(f"text: {artifact.extraction_status.upper()}")
    print(f"pdf_ref: {artifact.pdf_ref}")
    print(f"metadata_ref: {artifact.metadata_ref}")
    print(f"text_ref: {artifact.text_ref}")
    print(f"provenance_ref: {artifact.provenance_ref}")
    print(f"source_hash: {artifact.source_hash}")
    print(f"text_hash: {artifact.text_hash}")
    print(f"revision: {artifact.arxiv_id}{artifact.revision}")
    print(f"extractor_version: {artifact.extractor_version}")
    print(f"report_ready: {str(artifact.report_ready).lower()}")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Parse one selected Arxiv ID/revision and run acquisition."""

    parser = argparse.ArgumentParser(description="Sprint 5A selected-paper source acquisition")
    parser.add_argument("--arxiv-id", required=True)
    parser.add_argument("--revision")
    return asyncio.run(_run(parser.parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
