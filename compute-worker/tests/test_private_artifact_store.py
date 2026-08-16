"""Regression tests for private artifact persistence and URI boundaries."""

from datetime import datetime, timezone

import pytest

from compute_worker.domain.arxiv import SourceArtifact
from compute_worker.domain.private_artifact import PrivateArtifactError
from compute_worker.integration.private_artifact_store import FilesystemPrivateArtifactStore


def test_filesystem_store_persists_immutable_bytes_across_instances(tmp_path):
    first = FilesystemPrivateArtifactStore(tmp_path)
    record = first.put_immutable(
        key="sources/2608.00001/v1/pdf/hash.pdf",
        payload=b"%PDF-private",
        content_type="application/pdf",
        metadata={"paper_revision_id": "arxiv:2608.00001v1"},
    )

    second = FilesystemPrivateArtifactStore(tmp_path)
    assert record.ref == "private://sources/2608.00001/v1/pdf/hash.pdf"
    assert second.read(record.ref) == b"%PDF-private"
    assert (tmp_path / "sources/2608.00001/v1/pdf/hash.pdf.manifest.json").is_file()


def test_filesystem_store_rejects_public_or_traversal_references(tmp_path):
    store = FilesystemPrivateArtifactStore(tmp_path)
    with pytest.raises(PrivateArtifactError):
        store.read("https://arxiv.org/pdf/2608.00001v1")
    with pytest.raises(PrivateArtifactError):
        store.put_immutable(
            key="sources/../public.pdf",
            payload=b"private",
            content_type="application/pdf",
            metadata={},
        )


def test_source_artifact_rejects_public_references_and_raw_text():
    with pytest.raises(ValueError, match="private URIs"):
        SourceArtifact(
            source_id="arxiv:2608.00001v1",
            arxiv_id="2608.00001",
            revision="v1",
            pdf_ref="https://arxiv.org/pdf/2608.00001v1",
            source_hash="sha256:" + "a" * 64,
            metadata_ref="private://metadata.json",
            fetched_at=datetime.now(timezone.utc),
        )

    with pytest.raises(ValueError, match="private text reference"):
        SourceArtifact(
            source_id="arxiv:2608.00001v1",
            arxiv_id="2608.00001",
            revision="v1",
            pdf_ref="private://pdf",
            source_hash="sha256:" + "a" * 64,
            metadata_ref="private://metadata.json",
            fetched_at=datetime.now(timezone.utc),
            report_ready=True,
        )
