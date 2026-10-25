"""Proyeksi laporan dan job terbaru yang dipakai seluruh permukaan baca paper."""

from contracts.report_formats import SUPPORTED_PIPELINE_VERSIONS
from persistence.report_admission import REPORT_JOB_TYPES

_VERSIONS = ", ".join(f"'{version}'" for version in SUPPORTED_PIPELINE_VERSIONS)
_JOB_TYPES = ", ".join(f"'{job_type}'" for job_type in sorted(REPORT_JOB_TYPES))

REPORT_COLUMNS = """latest_job.job_id::text AS active_job_id, latest_job.next_attempt_at,
latest_job.error_reason, latest_job.status AS job_status,
split_part(latest_job.business_key, ':', 2) AS pipeline_version,
latest_report.id::text AS report_id
"""

REPORT_JOINS = f"""
LEFT JOIN LATERAL (
    SELECT j.job_id, j.next_attempt_at, j.error_reason, j.status, j.business_key
    FROM job_queue j
    WHERE j.tenant_id=p.tenant_id AND j.user_id=p.user_id
      AND j.job_type IN ({_JOB_TYPES})
      AND j.business_key = ANY(
          SELECT 'report:' || version || ':' || p.id::text
          FROM unnest(ARRAY[{_VERSIONS}]::text[]) AS formats(version)
      )
    ORDER BY j.created_at DESC, j.job_id DESC LIMIT 1
) latest_job ON true
LEFT JOIN LATERAL (
    SELECT r.id FROM reports r
    WHERE r.tenant_id=p.tenant_id AND r.user_id=p.user_id AND r.paper_id=p.id
      AND r.deleted_at IS NULL AND r.status='report_ready'
      AND r.pipeline_version IN ({_VERSIONS})
    ORDER BY r.generated_at DESC, r.id DESC LIMIT 1
) latest_report ON true
"""
