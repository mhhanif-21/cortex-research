"""Menyimpan snapshot arXiv global tanpa mencampurnya dengan konfigurasi akun."""
from alembic import op

revision = "c11arxivgroups01"
down_revision = "c10reportadmission01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Membuat cache tunggal metadata publik dengan akses terbatas pada role layanan."""
    op.execute("""
        CREATE TABLE cortex.arxiv_group_snapshots (
            id integer PRIMARY KEY CHECK (id=1),
            announcement_date date NOT NULL,
            total_unique bigint NOT NULL CHECK (total_unique>=0),
            group_counts jsonb NOT NULL CHECK (jsonb_typeof(group_counts)='object'),
            updated_at timestamptz NOT NULL
        );
        ALTER TABLE cortex.arxiv_group_snapshots ENABLE ROW LEVEL SECURITY;
        CREATE POLICY cortex_group_read ON cortex.arxiv_group_snapshots
            FOR SELECT TO cortex_api,cortex_worker USING (true);
        CREATE POLICY cortex_group_write ON cortex.arxiv_group_snapshots
            FOR ALL TO cortex_worker USING (true) WITH CHECK (true);
        GRANT SELECT ON cortex.arxiv_group_snapshots TO cortex_api;
        GRANT SELECT,INSERT,UPDATE,DELETE ON cortex.arxiv_group_snapshots TO cortex_worker;
    """)


def downgrade() -> None:
    """Menghapus cache global tanpa mengubah cache dan konfigurasi per akun."""
    op.execute("DROP TABLE cortex.arxiv_group_snapshots")
