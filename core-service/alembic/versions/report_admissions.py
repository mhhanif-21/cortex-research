"""Menambahkan ledger unit laporan tanpa menafsirkan ulang pemakaian provider."""

from alembic import op

revision = "c10reportadmission01"
down_revision = "b9cortexnamespace01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Membuat ledger dan mengakui job aktif lama berdasarkan hari akun asalnya."""
    op.execute("""
        CREATE TABLE cortex.report_admissions (
            job_id uuid PRIMARY KEY REFERENCES cortex.job_queue(job_id) ON DELETE CASCADE
                DEFERRABLE INITIALLY DEFERRED,
            tenant_id uuid NOT NULL,
            user_id uuid NOT NULL,
            local_date date NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX idx_report_admissions_scope_day
            ON cortex.report_admissions(tenant_id,user_id,local_date);
        ALTER TABLE cortex.report_admissions ENABLE ROW LEVEL SECURITY;
        CREATE POLICY cortex_service_access ON cortex.report_admissions
            TO cortex_api,cortex_worker USING (true) WITH CHECK (true);
        GRANT SELECT,INSERT,UPDATE,DELETE ON cortex.report_admissions TO cortex_api,cortex_worker;
        INSERT INTO cortex.report_admissions(job_id,tenant_id,user_id,local_date,created_at)
        SELECT j.job_id,j.tenant_id,j.user_id,
               (j.created_at AT TIME ZONE COALESCE(z.name,'Asia/Jakarta'))::date,j.created_at
        FROM cortex.job_queue j
        LEFT JOIN cortex.user_settings s ON s.tenant_id=j.tenant_id AND s.user_id=j.user_id
        LEFT JOIN pg_timezone_names z ON z.name=s.timezone
        WHERE j.job_type IN ('report_generation_v2','report_generation','generate_report')
          AND j.status IN ('queued','running','retryable');
    """)


def downgrade() -> None:
    """Menghapus hanya ledger laporan tambahan pada rollback schema eksplisit."""
    op.execute("DROP TABLE cortex.report_admissions")
