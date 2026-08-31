"""Create tenant-scoped manifest rows for private original-PDF figure assets."""

from alembic import op


revision = "f134t13"
down_revision = "f134t10"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create the private bucket where Supabase exposes its Storage schema."""

    op.execute(
        """
        CREATE TABLE report_private_assets (
          id uuid PRIMARY KEY,
          report_id uuid NOT NULL REFERENCES reports(id),
          tenant_id uuid NOT NULL,
          user_id uuid NOT NULL,
          visual_id text NOT NULL CHECK (char_length(visual_id) BETWEEN 1 AND 160),
          object_key text NOT NULL UNIQUE CHECK (object_key ~ '^tenants/[0-9a-f-]+/users/[0-9a-f-]+/reports/[0-9a-f-]+/assets/'),
          source_hash text NOT NULL CHECK (source_hash ~ '^sha256:[0-9a-f]{64}$'),
          content_hash text NOT NULL CHECK (content_hash ~ '^sha256:[0-9a-f]{64}$'),
          content_type text NOT NULL CHECK (content_type = 'image/jpeg'),
          content_length integer NOT NULL CHECK (content_length BETWEEN 1 AND 4194304),
          created_at timestamptz NOT NULL DEFAULT now(),
          deleted_at timestamptz NULL,
          purged_at timestamptz NULL,
          UNIQUE (report_id, visual_id)
        );
        CREATE INDEX idx_report_private_assets_scope_active
          ON report_private_assets(tenant_id, user_id, report_id)
          WHERE deleted_at IS NULL AND purged_at IS NULL;
        CREATE INDEX idx_report_private_assets_pending_purge
          ON report_private_assets(deleted_at)
          WHERE deleted_at IS NOT NULL AND purged_at IS NULL;
        ALTER TABLE report_private_assets ENABLE ROW LEVEL SECURITY;
        CREATE POLICY select_own ON report_private_assets FOR SELECT USING (is_current_user(user_id));
        CREATE POLICY insert_own ON report_private_assets FOR INSERT WITH CHECK (is_current_user(user_id));
        CREATE POLICY update_own ON report_private_assets FOR UPDATE USING (is_current_user(user_id));
        CREATE POLICY delete_own ON report_private_assets FOR DELETE USING (is_current_user(user_id));

        DO $$
        BEGIN
          IF to_regclass('storage.buckets') IS NOT NULL THEN
            INSERT INTO storage.buckets (id, name, public)
            VALUES ('private-report-assets', 'private-report-assets', false)
            ON CONFLICT (id) DO UPDATE SET public = false;
          END IF;
        END $$;
        """
    )


def downgrade() -> None:
    # Published private assets are removed only through the reconciled lifecycle.
    pass
