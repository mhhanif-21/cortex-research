"""Meresolusi masukan laporan dari batas sumber T06 privat."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Mapping, Sequence

from contracts.report_schemas import EvidenceReference
from compute_worker.domain.digests import sha256_text as _sha256
from compute_worker.domain.private_artifact import PrivateArtifactError, PrivateArtifactStore


class ReportSourceResolutionError(ValueError):
    """Raised when a report source cannot be proven private and complete."""


@dataclass(frozen=True)
class ComparatorSource:
    """Sumber teks pembanding beserta referensi buktinya."""
    candidate_id: str
    source_id: str
    text: str
    evidence_refs: tuple[EvidenceReference, ...]


@dataclass(frozen=True)
class ReportSourceBundle:
    """Kumpulan sumber laporan beserta metadata revisi dan hash-nya."""
    source_ref: str
    source_id: str
    revision: str
    source_hash: str
    paper_text: str
    metadata_text: str
    evidence_refs: tuple[EvidenceReference, ...]
    comparators: Mapping[str, ComparatorSource]


def _evidence_for_text(source_id: str, text: str, *, prefix: str) -> tuple[EvidenceReference, ...]:
    """Membangun referensi evidence dari teks sumber paper yang sudah diakuisisi."""
    chunks = [chunk.strip() for chunk in text.splitlines() if chunk.strip()]
    if not chunks and text.strip():
        chunks = [text.strip()]
    refs: list[EvidenceReference] = []
    for index, chunk in enumerate(chunks[:32], start=1):
        quote = chunk[:1200]
        refs.append(
            EvidenceReference(
                evidence_id=f"{prefix}-{index:03d}",
                source_id=source_id,
                quote=quote,
                source_section=None,
                relation="supports",
                quote_hash=_sha256(quote),
            )
        )
    return tuple(refs)


class PrivateReportSourceResolver:
    """Read a T06 provenance manifest and its private text artifacts."""

    def __init__(self, artifact_store: PrivateArtifactStore) -> None:
        """Mengikat artifact_store untuk operasi PrivateReportSourceResolver."""
        self._artifact_store = artifact_store

    def resolve(self, provenance_ref: str, *, candidate_ids: Sequence[str] = ()) -> ReportSourceBundle:
        """Meresolusi bundle sumber laporan dari manifest penyimpanan privat."""
        try:
            manifest = json.loads(self._artifact_store.read(provenance_ref).decode("utf-8"))
        except (PrivateArtifactError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ReportSourceResolutionError("private source manifest is unavailable or invalid") from exc

        if manifest.get("validation_status") != "passed":
            raise ReportSourceResolutionError("private source manifest is not validated")
        text_ref = manifest.get("text_ref")
        metadata_ref = manifest.get("metadata_ref")
        if not isinstance(text_ref, str) or not isinstance(metadata_ref, str):
            raise ReportSourceResolutionError("report requires private text and metadata references")

        try:
            paper_bytes = self._artifact_store.read(text_ref)
            metadata_bytes = self._artifact_store.read(metadata_ref)
        except PrivateArtifactError as exc:
            raise ReportSourceResolutionError("required private source artifact is unavailable") from exc

        paper_text = paper_bytes.decode("utf-8")
        metadata_text = metadata_bytes.decode("utf-8")
        if not paper_text.strip() or not metadata_text.strip():
            raise ReportSourceResolutionError("private source text and metadata must be non-empty")
        expected_text_hash = manifest.get("text_hash")
        if expected_text_hash and expected_text_hash != _sha256(paper_text):
            raise ReportSourceResolutionError("private source text hash mismatch")

        source_id = str(manifest.get("paper_revision_id") or "")
        revision = str(manifest.get("resolved_revision") or "")
        source_hash = str(manifest.get("source_hash") or "")
        if not source_id or not revision or not source_hash.startswith("sha256:"):
            raise ReportSourceResolutionError("private source provenance is incomplete")

        evidence_refs = _evidence_for_text(source_id, paper_text, prefix="paper-span")
        if not evidence_refs:
            raise ReportSourceResolutionError("private source has no evidence spans")

        comparators = self._resolve_comparators(manifest, candidate_ids)
        return ReportSourceBundle(
            source_ref=provenance_ref,
            source_id=source_id,
            revision=revision,
            source_hash=source_hash,
            paper_text=paper_text,
            metadata_text=metadata_text,
            evidence_refs=evidence_refs,
            comparators=comparators,
        )

    def _resolve_comparators(
        self, manifest: Mapping[str, object], candidate_ids: Sequence[str]
    ) -> dict[str, ComparatorSource]:
        """Memuat paper pembanding yang diizinkan oleh scope dan manifest sumber laporan."""
        if not candidate_ids:
            return {}
        raw_comparators = manifest.get("comparators")
        if not isinstance(raw_comparators, list):
            raise ReportSourceResolutionError("candidate IDs require private comparator sources")
        by_id = {
            str(item.get("candidate_id")): item
            for item in raw_comparators
            if isinstance(item, dict) and item.get("candidate_id")
        }
        resolved: dict[str, ComparatorSource] = {}
        for candidate_id in candidate_ids:
            item = by_id.get(candidate_id)
            if item is None or not isinstance(item.get("text_ref"), str):
                raise ReportSourceResolutionError("comparator source is missing or not private")
            try:
                text = self._artifact_store.read(str(item["text_ref"])).decode("utf-8")
            except (PrivateArtifactError, UnicodeDecodeError) as exc:
                raise ReportSourceResolutionError("comparator artifact is unavailable") from exc
            if not text.strip():
                raise ReportSourceResolutionError("comparator artifact is empty")
            source_id = str(item.get("source_id") or candidate_id)
            resolved[candidate_id] = ComparatorSource(
                candidate_id=candidate_id,
                source_id=source_id,
                text=text,
                evidence_refs=_evidence_for_text(source_id, text, prefix=f"{candidate_id}-span"),
            )
        return resolved


__all__ = [
    "ComparatorSource",
    "PrivateReportSourceResolver",
    "ReportSourceBundle",
    "ReportSourceResolutionError",
]
