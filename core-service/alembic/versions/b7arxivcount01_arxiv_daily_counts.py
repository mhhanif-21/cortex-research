"""Persiapan penghitung arXiv harian persisten dengan isolasi tenant dan pengguna."""

from alembic import op


revision = "b7arxivcount01"
down_revision = "b3reportfilters01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Membuat penyimpanan nilai terakhir penghitung arXiv dan kebijakan RLS aktif."""
    op.execute("""
        CREATE TABLE arxiv_daily_counts (
            tenant_id uuid NOT NULL,
            user_id uuid NOT NULL,
            local_date date NOT NULL,
            count bigint NOT NULL CHECK (count >= 0),
            updated_at timestamptz NOT NULL,
            timezone text NOT NULL,
            category_codes text[] NOT NULL,
            refresh_hour timestamptz NOT NULL,
            PRIMARY KEY (tenant_id, user_id, local_date)
        );
        ALTER TABLE arxiv_daily_counts ENABLE ROW LEVEL SECURITY;
        CREATE POLICY scoped_counter_access ON arxiv_daily_counts
            FOR ALL
            USING (is_current_user(user_id) AND is_tenant_member(tenant_id))
            WITH CHECK (is_current_user(user_id) AND is_tenant_member(tenant_id));
    """)


def downgrade() -> None:
    """Menghapus penyimpanan penghitung arXiv beserta kebijakan aksesnya."""
    op.execute("DROP TABLE arxiv_daily_counts")
