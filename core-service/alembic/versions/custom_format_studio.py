"""Menyimpan draft Studio, command durable dan revisi format pengguna secara terisolasi."""

from alembic import op

revision = "c12formatstudio01"
down_revision = "c11arxivgroups01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Menambahkan objek Studio dan identitas format tanpa mengubah laporan bawaan."""
    op.execute("""
        CREATE TABLE cortex.format_studio_rooms (
            id uuid PRIMARY KEY, tenant_id uuid NOT NULL, user_id uuid NOT NULL,
            version integer NOT NULL DEFAULT 1 CHECK (version>0),
            state_json jsonb NOT NULL CHECK (jsonb_typeof(state_json)='object'),
            created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE(tenant_id,user_id,id),
            FOREIGN KEY (tenant_id,user_id) REFERENCES cortex.memberships(tenant_id,user_id) ON DELETE CASCADE
        );
        CREATE INDEX idx_studio_rooms_owner ON cortex.format_studio_rooms(tenant_id,user_id,updated_at DESC,id);
        CREATE TABLE cortex.report_formats (
            id uuid PRIMARY KEY, tenant_id uuid NOT NULL, user_id uuid NOT NULL,
            name text NOT NULL CHECK (length(name) BETWEEN 1 AND 100),
            latest_revision integer NOT NULL CHECK (latest_revision>0), archived_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE(tenant_id,user_id,id),
            FOREIGN KEY (tenant_id,user_id) REFERENCES cortex.memberships(tenant_id,user_id) ON DELETE CASCADE
        );
        CREATE INDEX idx_report_formats_owner ON cortex.report_formats(tenant_id,user_id,created_at DESC,id);
        CREATE TABLE cortex.report_format_revisions (
            format_id uuid NOT NULL, tenant_id uuid NOT NULL, user_id uuid NOT NULL,
            revision integer NOT NULL CHECK (revision>0), specification jsonb NOT NULL,
            specification_hash text NOT NULL CHECK (specification_hash ~ '^[0-9a-f]{64}$'),
            summary_hash text NOT NULL CHECK (summary_hash ~ '^[0-9a-f]{64}$'),
            created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(format_id,revision),
            UNIQUE(tenant_id,user_id,format_id,revision),
            CHECK (jsonb_typeof(specification)='object'),
            FOREIGN KEY(tenant_id,user_id,format_id) REFERENCES cortex.report_formats(tenant_id,user_id,id) ON DELETE CASCADE
        );
        CREATE FUNCTION cortex.prevent_format_revision_update() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Published format revisions are immutable'; END $$;
        CREATE TRIGGER immutable_format_revision BEFORE UPDATE ON cortex.report_format_revisions
            FOR EACH ROW EXECUTE FUNCTION cortex.prevent_format_revision_update();
        ALTER TABLE cortex.report_formats ADD CONSTRAINT report_format_latest_revision
            FOREIGN KEY(id,latest_revision) REFERENCES cortex.report_format_revisions(format_id,revision)
            DEFERRABLE INITIALLY DEFERRED;
        CREATE TABLE cortex.format_studio_commands (
            id uuid PRIMARY KEY REFERENCES cortex.job_queue(job_id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,
            tenant_id uuid NOT NULL, user_id uuid NOT NULL, room_id uuid,
            kind text NOT NULL CHECK(kind IN ('attach','chat','continue','summarize','publish','report')),
            idempotency_key uuid NOT NULL, request_hash text NOT NULL, payload jsonb NOT NULL,
            status text NOT NULL DEFAULT 'queued' CHECK(status IN ('queued','running','succeeded','paused','failed')),
            result jsonb, failure_code text, created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE(tenant_id,user_id,idempotency_key),
            CHECK ((kind='report' AND room_id IS NULL) OR (kind<>'report' AND room_id IS NOT NULL)),
            FOREIGN KEY(tenant_id,user_id,room_id) REFERENCES cortex.format_studio_rooms(tenant_id,user_id,id) ON DELETE CASCADE
        );
        CREATE UNIQUE INDEX idx_studio_active_command ON cortex.format_studio_commands(room_id)
            WHERE room_id IS NOT NULL AND status IN ('queued','running');
        ALTER TABLE cortex.reports ADD COLUMN format_id uuid, ADD COLUMN format_revision integer;
        ALTER TABLE cortex.reports ADD CONSTRAINT report_custom_format_reference
            CHECK ((pipeline_version IS DISTINCT FROM 'custom_format_v1' AND format_id IS NULL AND format_revision IS NULL) OR
                   (pipeline_version='custom_format_v1' AND format_id IS NOT NULL AND format_revision IS NOT NULL));
        ALTER TABLE cortex.reports ADD CONSTRAINT report_format_revision_scope
            FOREIGN KEY(tenant_id,user_id,format_id,format_revision)
            REFERENCES cortex.report_format_revisions(tenant_id,user_id,format_id,revision);
        DROP INDEX cortex.idx_reports_active;
        CREATE UNIQUE INDEX idx_reports_active ON cortex.reports
            (user_id,paper_id,pipeline_version,COALESCE(format_id::text,'')) WHERE deleted_at IS NULL;
    """)
    for table in ("format_studio_rooms", "format_studio_commands", "report_formats", "report_format_revisions"):
        op.execute(f"""
            ALTER TABLE cortex.{table} ENABLE ROW LEVEL SECURITY;
            CREATE POLICY cortex_service_access ON cortex.{table}
                TO cortex_api,cortex_worker USING(true) WITH CHECK(true);
            GRANT SELECT,INSERT,UPDATE,DELETE ON cortex.{table} TO cortex_api,cortex_worker;
        """)


def downgrade() -> None:
    """Menolak rollback destruktif jika laporan custom sudah dipublikasikan."""
    op.execute("""
        DO $$ BEGIN
            IF EXISTS(SELECT 1 FROM cortex.reports WHERE format_id IS NOT NULL) THEN
                RAISE EXCEPTION 'Remove custom reports explicitly before downgrading Format Studio';
            END IF;
        END $$;
        DROP INDEX cortex.idx_reports_active;
        CREATE UNIQUE INDEX idx_reports_active ON cortex.reports(user_id,paper_id,pipeline_version) WHERE deleted_at IS NULL;
        ALTER TABLE cortex.reports DROP COLUMN format_id, DROP COLUMN format_revision;
        DROP TABLE cortex.format_studio_commands, cortex.report_format_revisions, cortex.report_formats, cortex.format_studio_rooms;
        DROP FUNCTION cortex.prevent_format_revision_update();
    """)
