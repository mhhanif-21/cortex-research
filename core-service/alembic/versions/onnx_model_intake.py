"""Add durable private ONNX artifact metadata and owner-scoped active pointers."""

from alembic import op


revision = "f134t14"
down_revision = "f134t13"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Expand the immutable registry without deleting prior model evidence."""

    op.execute(
        """
        ALTER TABLE model_registry ADD COLUMN IF NOT EXISTS object_key text;
        ALTER TABLE model_registry ADD COLUMN IF NOT EXISTS manifest_hash text;
        ALTER TABLE model_registry ADD COLUMN IF NOT EXISTS byte_size integer;
        ALTER TABLE model_registry ADD COLUMN IF NOT EXISTS validated_at timestamptz;
        ALTER TABLE model_registry ADD CONSTRAINT ck_model_registry_object_key
          CHECK (object_key IS NULL OR object_key ~ '^tenants/[0-9a-f-]+/users/[0-9a-f-]+/models/[0-9a-f]{64}\\.onnx$');
        ALTER TABLE model_registry ADD CONSTRAINT ck_model_registry_manifest_hash
          CHECK (manifest_hash IS NULL OR manifest_hash ~ '^sha256:[0-9a-f]{64}$');
        ALTER TABLE model_registry ADD CONSTRAINT ck_model_registry_byte_size
          CHECK (byte_size IS NULL OR byte_size BETWEEN 1 AND 268435456);
        ALTER TABLE model_registry ADD CONSTRAINT uq_model_registry_owner_version
          UNIQUE (tenant_id, user_id, artifact_id, artifact_version);
        CREATE INDEX IF NOT EXISTS idx_model_registry_owner_lifecycle
          ON model_registry(tenant_id, user_id, lifecycle_state, created_at DESC);
        CREATE UNIQUE INDEX IF NOT EXISTS uq_model_assignment_one_active_owner
          ON model_assignments(tenant_id, user_id) WHERE active = true;

        DROP POLICY IF EXISTS select_own ON model_registry;
        DROP POLICY IF EXISTS insert_own ON model_registry;
        DROP POLICY IF EXISTS update_own ON model_registry;
        DROP POLICY IF EXISTS delete_own ON model_registry;
        CREATE POLICY select_owner ON model_registry FOR SELECT
          USING (is_current_user(user_id) AND is_tenant_owner(tenant_id));
        CREATE POLICY insert_owner ON model_registry FOR INSERT
          WITH CHECK (is_current_user(user_id) AND is_tenant_owner(tenant_id));
        CREATE POLICY update_owner ON model_registry FOR UPDATE
          USING (is_current_user(user_id) AND is_tenant_owner(tenant_id))
          WITH CHECK (is_current_user(user_id) AND is_tenant_owner(tenant_id));
        CREATE POLICY delete_owner ON model_registry FOR DELETE
          USING (is_current_user(user_id) AND is_tenant_owner(tenant_id));

        DROP POLICY IF EXISTS select_own ON model_assignments;
        DROP POLICY IF EXISTS insert_own ON model_assignments;
        DROP POLICY IF EXISTS update_own ON model_assignments;
        DROP POLICY IF EXISTS delete_own ON model_assignments;
        CREATE POLICY select_owner ON model_assignments FOR SELECT
          USING (is_current_user(user_id) AND is_tenant_owner(tenant_id));
        CREATE POLICY insert_owner ON model_assignments FOR INSERT
          WITH CHECK (is_current_user(user_id) AND is_tenant_owner(tenant_id));
        CREATE POLICY update_owner ON model_assignments FOR UPDATE
          USING (is_current_user(user_id) AND is_tenant_owner(tenant_id))
          WITH CHECK (is_current_user(user_id) AND is_tenant_owner(tenant_id));
        CREATE POLICY delete_owner ON model_assignments FOR DELETE
          USING (is_current_user(user_id) AND is_tenant_owner(tenant_id));

        DO $$
        BEGIN
          IF to_regclass('storage.buckets') IS NOT NULL THEN
            INSERT INTO storage.buckets (id, name, public)
            VALUES ('private-personalization-models', 'private-personalization-models', false)
            ON CONFLICT (id) DO UPDATE SET public = false;
          END IF;
        END $$;
        """
    )


def downgrade() -> None:
    """Forward-fix is required to preserve immutable owner model evidence."""
