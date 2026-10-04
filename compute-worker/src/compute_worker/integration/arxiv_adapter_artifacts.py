"""Mixin persistensi artefak privat untuk adapter Arxiv live."""

from __future__ import annotations

import json
from hashlib import sha256

from compute_worker.domain.arxiv import RawCandidate
from compute_worker.integration.arxiv_adapter_support import (
    ARTIFACT_VERSION,
    EXTRACTOR_VERSION,
)


class ArxivArtifactMixin:
    """Menyimpan metadata, PDF, teks, dan provenans secara privat."""

    def _store_metadata(self, candidate: RawCandidate, payload: bytes) -> str:
        """Menyimpan metadata provider secara privat sebelum mengembalikan referensi."""

        content_hash = sha256(payload).hexdigest()
        record = self._artifact_store.put_immutable(
            key=(
                f"sources/{candidate.arxiv_id}/{candidate.revision}/metadata/"
                f"{content_hash}.json"
            ),
            payload=payload,
            content_type="application/json",
            metadata={
                "paper_revision_id": f"arxiv:{candidate.arxiv_id}{candidate.revision}",
                "artifact_kind": "metadata",
                "artifact_version": ARTIFACT_VERSION,
            },
        )
        return record.ref

    def _store_pdf(self, candidate: RawCandidate, payload: bytes, source_hash: str) -> str:
        """Menyimpan PDF asli di bawah URI privat ber-alamat konten."""

        record = self._artifact_store.put_immutable(
            key=f"sources/{candidate.arxiv_id}/{candidate.revision}/pdf/{source_hash.removeprefix('sha256:')}.pdf",
            payload=payload,
            content_type="application/pdf",
            metadata={
                "paper_revision_id": f"arxiv:{candidate.arxiv_id}{candidate.revision}",
                "source_hash": source_hash,
                "artifact_kind": "pdf",
                "artifact_version": ARTIFACT_VERSION,
            },
        )
        return record.ref

    def _store_text(
        self,
        candidate: RawCandidate,
        payload: bytes,
        source_hash: str,
        text_hash: str,
    ) -> str:
        """Menyimpan teks ternormalisasi secara privat dengan provenans sumber."""

        record = self._artifact_store.put_immutable(
            key=f"sources/{candidate.arxiv_id}/{candidate.revision}/text/{text_hash.removeprefix('sha256:')}.txt",
            payload=payload,
            content_type="text/plain; charset=utf-8",
            metadata={
                "paper_revision_id": f"arxiv:{candidate.arxiv_id}{candidate.revision}",
                "source_hash": source_hash,
                "text_hash": text_hash,
                "extractor_version": EXTRACTOR_VERSION,
                "artifact_kind": "normalized_text",
                "artifact_version": ARTIFACT_VERSION,
            },
        )
        return record.ref

    def _store_provenance(
        self,
        *,
        candidate: RawCandidate,
        source_hash: str,
        source_hash_scope: str,
        metadata_ref: str,
        pdf_ref: str | None,
        text_ref: str | None = None,
        text_hash: str | None = None,
    ) -> str:
        """Menyimpan manifest terredaksi yang mengikat revisi, hash, dan referensi."""

        manifest = {
            "paper_revision_id": f"arxiv:{candidate.arxiv_id}{candidate.revision}",
            "requested_arxiv_id": candidate.arxiv_id,
            "resolved_revision": candidate.revision,
            "source_hash": source_hash,
            "source_hash_scope": source_hash_scope,
            "metadata_ref": metadata_ref,
            "pdf_ref": pdf_ref,
            "text_ref": text_ref,
            "text_hash": text_hash,
            "extractor_version": EXTRACTOR_VERSION if text_ref else None,
            "artifact_version": ARTIFACT_VERSION,
            "validation_status": "passed",
        }
        payload = json.dumps(manifest, sort_keys=True, ensure_ascii=False).encode("utf-8")
        # Manifest adalah artefak immutable tersendiri. Identitasnya harus mencakup
        # setiap field provenans, bukan hanya hash payload sumber; jika tidak, volume
        # persisten dapat bertabrakan dengan manifest lama untuk revisi sumber sama.
        manifest_hash = sha256(payload).hexdigest()
        record = self._artifact_store.put_immutable(
            key=(
                f"sources/{candidate.arxiv_id}/{candidate.revision}/provenance/"
                f"{manifest_hash}.json"
            ),
            payload=payload,
            content_type="application/json",
            metadata={
                "paper_revision_id": f"arxiv:{candidate.arxiv_id}{candidate.revision}",
                "source_hash": source_hash,
                "artifact_kind": "provenance_manifest",
                "artifact_version": ARTIFACT_VERSION,
            },
        )
        return record.ref
