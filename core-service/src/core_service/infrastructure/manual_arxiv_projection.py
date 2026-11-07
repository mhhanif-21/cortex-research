"""Proyeksi status dan cache pratinjau arXiv manual yang dipakai repository produksi."""

from typing import Any
from uuid import UUID
from contracts.digests import sha256_text

def _normalize_public_status(status: str) -> str:
    """Memetakan status internal job queue menjadi status publik yang stabil."""

    if status == "running":
        return "running"
    if status == "succeeded":
        return "succeeded"
    if status in {"failed", "cancelled"}:
        return "failed"
    return "queued"


def _expected_abstract_hash(abstract_en: str) -> str:
    """Menghitung hash sumber abstrak Inggris untuk validasi cache terjemahan."""

    return sha256_text(abstract_en)


def _cached_translation_valid(existing: Any, abstract_en: str, translator_version: str) -> bool:
    """Memvalidasi cache terjemahan berdasarkan hash sumber dan versi translator."""

    stored_hash = existing.get("abstract_hash")
    if stored_hash and stored_hash != _expected_abstract_hash(abstract_en):
        return False
    return existing.get("cached_translator_version") == translator_version


def _existing_state(existing: Any) -> tuple[str, UUID | None, UUID | None, UUID | None, str | None]:
    """Menentukan status pratinjau paper yang sudah ada beserta pesannya."""

    if not existing:
        return "none", None, None, None, None
    paper_id = existing.get("paper_id")
    report_id = existing.get("report_id")
    job_id = existing.get("job_id")
    if existing.get("excluded"):
        return "excluded", None, paper_id, None, "Paper ini ada dalam daftar pengecualian permanen Anda."
    if report_id:
        return "ready", report_id, paper_id, job_id, "Laporan untuk paper ini sudah selesai dibuat dan siap dibaca."
    if job_id or existing.get("paper_status") == "processing":
        return "processing", None, paper_id, job_id, "Paper ini sedang dalam proses pengerjaan oleh worker."
    if existing.get("paper_status") == "deferred":
        return "deferred", None, paper_id, None, "Paper ini sudah tersimpan dalam daftar tertunda Anda."
    return "none", None, paper_id, None, None


_EXISTING_SELECT = """
    SELECT p.id AS paper_id, p.status::text AS paper_status,
           p.abstract_id, p.translation_status, p.abstract_hash,
           EXISTS(SELECT 1 FROM exclusions e WHERE e.tenant_id=$1 AND e.user_id=$2 AND e.paper_id=p.id) AS excluded,
           (SELECT r.id FROM reports r WHERE r.paper_id=p.id AND r.status='report_ready' AND r.deleted_at IS NULL AND r.pipeline_version=$5 AND r.format_id IS NOT DISTINCT FROM $6::uuid LIMIT 1) AS report_id,
           (SELECT j.job_id FROM job_queue j WHERE j.tenant_id=$1 AND j.user_id=$2 AND j.job_type=CASE WHEN $6::uuid IS NULL THEN 'report_generation_v2' ELSE 'custom_format_report' END
              AND j.business_key=CASE WHEN $6::uuid IS NULL THEN CONCAT('report:',$5,':',p.id) ELSE CONCAT('custom:',$6::text,':',p.id) END AND j.status IN ('queued','running','retryable') ORDER BY j.created_at DESC LIMIT 1) AS job_id,
           (SELECT a.metadata->>'translator_version' FROM audit_log a WHERE a.tenant_id=$1 AND a.user_id=$2
              AND a.entity_type='paper' AND a.entity_id=p.id::text AND a.event_type='translation_cached'
              AND a.metadata->>'source_hash'=p.abstract_hash ORDER BY a.created_at DESC LIMIT 1) AS cached_translator_version
    FROM papers p
    WHERE p.tenant_id=$1 AND p.user_id=$2 AND p.arxiv_id=$3 AND p.source_revision=$4
    {lock}
    LIMIT 1
"""


