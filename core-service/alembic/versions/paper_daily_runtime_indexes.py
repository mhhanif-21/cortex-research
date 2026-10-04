"""Add scoped indexes for durable paper and daily-list runtime reads.

Revision ID: c4f134t04
Revises: b6a7e9d4f012
"""

from typing import Sequence, Union

from alembic import op


revision: str = "c4f134t04"
down_revision: Union[str, None] = "b6a7e9d4f012"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Keep tenant/user reads and stable cursor pagination index-backed."""
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_papers_scope_updated "
        "ON papers(tenant_id, user_id, updated_at DESC, id DESC);"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_daily_lists_scope_date "
        "ON daily_lists(tenant_id, user_id, local_date);"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_daily_list_items_scope_rank "
        "ON daily_list_items(daily_list_id, tenant_id, user_id, rank, id);"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_exclusions_scope_paper "
        "ON exclusions(tenant_id, user_id, paper_id);"
    )


def downgrade() -> None:
    """Forward-fix policy keeps additive production indexes in place."""
    pass
