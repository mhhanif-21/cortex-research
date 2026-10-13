"""Add report list keyset and contribution tag filter indexes."""

from alembic import op


revision = "b3reportfilters01"
down_revision = "f134t17"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE INDEX IF NOT EXISTS idx_reports_scope_generated
      ON reports(tenant_id, user_id, generated_at DESC, id DESC);
    CREATE INDEX IF NOT EXISTS idx_report_contribution_tags_dimension
      ON report_contribution_tags(tenant_id, user_id, dimension, tag_code, report_id);
    """)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_report_contribution_tags_dimension")
    op.execute("DROP INDEX IF EXISTS idx_reports_scope_generated")
