"""Tambahkan kolom artefak generik untuk format laporan non-v2.

Revision ID: f134t17
Revises: f134t16
Create Date: 2026-10-08
"""

from typing import Sequence, Union

from alembic import op


revision: str = "f134t17"
down_revision: Union[str, None] = "f134t16"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_V2_ONLY_COLUMNS: tuple[str, ...] = (
    "normalized_paper_json",
    "content_plan_json",
    "structure_plan_json",
    "section_bodies_json",
    "quality_result_json",
    "provider_summary_json",
    "signal_json",
    "checkpoint_json",
    "provenance_json",
    "rendered_html",
    "rendered_html_hash",
)


def upgrade() -> None:
    """Lunakkan kolom khusus v2 dan sediakan satu kolom payload format generik."""

    for column in _V2_ONLY_COLUMNS:
        op.execute(
            f"ALTER TABLE report_pipeline_artifacts ALTER COLUMN {column} DROP NOT NULL;"
        )
    op.execute(
        "ALTER TABLE report_pipeline_artifacts ADD COLUMN IF NOT EXISTS format_payload jsonb;"
    )


def downgrade() -> None:
    """Kembalikan kolom khusus v2 menjadi wajib setelah membuang baris format lain."""

    op.execute(
        "DELETE FROM report_pipeline_artifacts "
        "WHERE pipeline_version <> 'html_single_paper_v2';"
    )
    op.execute("ALTER TABLE report_pipeline_artifacts DROP COLUMN IF EXISTS format_payload;")
    for column in _V2_ONLY_COLUMNS:
        op.execute(
            f"ALTER TABLE report_pipeline_artifacts ALTER COLUMN {column} SET NOT NULL;"
        )
