"""Mixin orkestrasi pengambilan sumber untuk adapter Arxiv live."""

from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
from urllib.parse import urlencode

from compute_worker.domain.arxiv import (
    ArxivFetchInput,
    ArxivMalformedDataError,
    SourceArtifact,
)
from compute_worker.integration.arxiv_adapter_support import (
    ARTIFACT_VERSION,
    EXTRACTOR_VERSION,
    MAX_METADATA_BYTES,
    _is_allowlisted_https_url,
)


class ArxivFetchMixin:
    """Mengambil metadata lalu PDF ArXiv yang diizinkan bila diminta."""

    def _fetch_sync(self, request: ArxivFetchInput) -> SourceArtifact:
        """Mengambil metadata, lalu PDF allowlist saat diminta."""

        requested_ref = f"{request.arxiv_id}{request.revision or ''}"
        metadata_url = f"{self._api_url}?{urlencode({'id_list': requested_ref})}"
        metadata_payload = self._request_bytes(
            metadata_url,
            accept="application/atom+xml",
            max_bytes=MAX_METADATA_BYTES,
        )
        metadata_output = self._parse_feed(metadata_payload, f"source:{requested_ref}")
        matches = [
            candidate
            for candidate in metadata_output.candidates
            if candidate.arxiv_id == request.arxiv_id
            and (request.revision is None or candidate.revision == request.revision)
        ]
        if len(matches) != 1:
            raise ArxivMalformedDataError("Arxiv source metadata did not match the requested revision")
        candidate = matches[0]

        if request.expected_content == "metadata":
            metadata_hash = f"sha256:{sha256(metadata_payload).hexdigest()}"
            metadata_ref = self._store_metadata(candidate, metadata_payload)
            provenance_ref = self._store_provenance(
                candidate=candidate,
                source_hash=metadata_hash,
                source_hash_scope="metadata",
                metadata_ref=metadata_ref,
                pdf_ref=None,
            )
            return SourceArtifact(
                source_id=f"arxiv:{candidate.arxiv_id}{candidate.revision}",
                arxiv_id=candidate.arxiv_id,
                revision=candidate.revision,
                source_hash=metadata_hash,
                source_hash_scope="metadata",
                metadata_ref=metadata_ref,
                fetched_at=datetime.now(timezone.utc),
                artifact_version=ARTIFACT_VERSION,
                provenance_ref=provenance_ref,
            )

        if not candidate.pdf_url or not _is_allowlisted_https_url(candidate.pdf_url):
            raise ArxivMalformedDataError("Arxiv metadata has no allowlisted HTTPS PDF URL")
        pdf_payload = self._request_bytes(
            candidate.pdf_url,
            accept="application/pdf",
            max_bytes=self._max_pdf_bytes,
        )
        if not pdf_payload.startswith(b"%PDF-"):
            raise ArxivMalformedDataError("Arxiv source is not a valid PDF")

        source_hash = f"sha256:{sha256(pdf_payload).hexdigest()}"
        metadata_ref = self._store_metadata(candidate, metadata_payload)
        pdf_ref = self._store_pdf(candidate, pdf_payload, source_hash)
        if request.expected_content == "pdf":
            provenance_ref = self._store_provenance(
                candidate=candidate,
                source_hash=source_hash,
                source_hash_scope="pdf",
                metadata_ref=metadata_ref,
                pdf_ref=pdf_ref,
            )
            return SourceArtifact(
                source_id=f"arxiv:{candidate.arxiv_id}{candidate.revision}",
                arxiv_id=candidate.arxiv_id,
                revision=candidate.revision,
                pdf_ref=pdf_ref,
                source_hash=source_hash,
                source_hash_scope="pdf",
                metadata_ref=metadata_ref,
                fetched_at=datetime.now(timezone.utc),
                artifact_version=ARTIFACT_VERSION,
                provenance_ref=provenance_ref,
            )

        full_text = self._extract_text(pdf_payload)
        text_payload = full_text.encode("utf-8")
        text_hash = f"sha256:{sha256(text_payload).hexdigest()}"
        text_ref = self._store_text(candidate, text_payload, source_hash, text_hash)
        provenance_ref = self._store_provenance(
            candidate=candidate,
            source_hash=source_hash,
            source_hash_scope="pdf",
            metadata_ref=metadata_ref,
            pdf_ref=pdf_ref,
            text_ref=text_ref,
            text_hash=text_hash,
        )
        return SourceArtifact(
            source_id=f"arxiv:{candidate.arxiv_id}{candidate.revision}",
            arxiv_id=candidate.arxiv_id,
            revision=candidate.revision,
            pdf_ref=pdf_ref,
            source_hash=source_hash,
            source_hash_scope="pdf",
            metadata_ref=metadata_ref,
            fetched_at=datetime.now(timezone.utc),
            text_ref=text_ref,
            text_hash=text_hash,
            extraction_status="ready",
            extractor_version=EXTRACTOR_VERSION,
            artifact_version=ARTIFACT_VERSION,
            provenance_ref=provenance_ref,
            report_ready=True,
        )
