"""Persist versioned HTML report pipeline artifacts without replacing legacy rows.

Revision ID: b6a7e9d4f012
Revises: 235d67e9f6fc
Create Date: 2026-08-27
"""

from typing import Sequence, Union

from alembic import op


revision: str = "b6a7e9d4f012"
down_revision: Union[str, None] = "235d67e9f6fc"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Old reports are retained as ``legacy`` and remain readable.  The revised
    # active index permits a separately versioned v2 report for the same paper.
    op.execute(
        "ALTER TABLE reports ADD COLUMN IF NOT EXISTS pipeline_version text NOT NULL DEFAULT 'legacy';"
    )
    op.execute("DROP INDEX IF EXISTS idx_reports_active;")
    op.execute(
        """
        CREATE UNIQUE INDEX idx_reports_active
        ON reports(user_id, paper_id, pipeline_version)
        WHERE deleted_at IS NULL;
        """
    )
    op.execute(
        """
        CREATE TABLE report_pipeline_artifacts (
            id uuid PRIMARY KEY,
            report_id uuid NOT NULL REFERENCES reports(id),
            tenant_id uuid NOT NULL,
            user_id uuid NOT NULL,
            job_id uuid NOT NULL REFERENCES job_queue(job_id),
            run_id uuid NOT NULL,
            pipeline_version text NOT NULL,
            graph_version text NOT NULL,
            source_hash text NOT NULL,
            normalized_paper_json jsonb NOT NULL,
            content_plan_json jsonb NOT NULL,
            structure_plan_json jsonb NOT NULL,
            section_bodies_json jsonb NOT NULL,
            quality_result_json jsonb NOT NULL,
            provider_summary_json jsonb NOT NULL,
            signal_json jsonb NOT NULL,
            checkpoint_json jsonb NOT NULL,
            provenance_json jsonb NOT NULL,
            rendered_html text NOT NULL,
            rendered_html_hash text NOT NULL,
            created_at timestamptz DEFAULT now(),
            updated_at timestamptz DEFAULT now(),
            version integer DEFAULT 1,
            UNIQUE (report_id),
            UNIQUE (job_id),
            UNIQUE (run_id)
        );
        CREATE INDEX idx_report_pipeline_artifacts_scope
        ON report_pipeline_artifacts(tenant_id, user_id, pipeline_version, created_at DESC);
        """
    )
    # The original RLS migration predates this additive table.  Apply the
    # equivalent own-row policy explicitly rather than altering legacy policy.
    op.execute("ALTER TABLE report_pipeline_artifacts ENABLE ROW LEVEL SECURITY;")
    op.execute(
        "CREATE POLICY select_own ON report_pipeline_artifacts FOR SELECT USING (is_current_user(user_id));"
    )
    op.execute(
        "CREATE POLICY insert_own ON report_pipeline_artifacts FOR INSERT WITH CHECK (is_current_user(user_id));"
    )
    op.execute(
        "CREATE POLICY update_own ON report_pipeline_artifacts FOR UPDATE USING (is_current_user(user_id));"
    )
    op.execute(
        "CREATE POLICY delete_own ON report_pipeline_artifacts FOR DELETE USING (is_current_user(user_id));"
    )


def downgrade() -> None:
    # Forward-fix policy: no destructive automatic downgrade for published artifacts.
    pass
