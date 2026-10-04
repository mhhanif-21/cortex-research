"""rls_baseline

Revision ID: 235d67e9f6fc
Revises: d8c09ae63ea8
Create Date: 2026-08-05 07:30:21.000000

"""
from typing import Sequence, Union
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '235d67e9f6fc'
down_revision: Union[str, None] = 'd8c09ae63ea8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

def upgrade() -> None:
    # 1. Supabase Auth compatibility
    # Supabase owns auth.uid()/auth.role() through supabase_admin. The
    # standalone PostgreSQL test database still needs the local mock helpers,
    # so create them only when the managed functions are absent.
    op.execute("""
    DO $migration$
    BEGIN
      IF to_regprocedure('auth.uid()') IS NULL THEN
        CREATE FUNCTION auth.uid() RETURNS uuid AS $function$
          SELECT NULLIF(current_setting('request.jwt.claims', true)::jsonb ->> 'sub', '')::uuid;
        $function$ LANGUAGE sql STABLE;
      END IF;

      IF to_regprocedure('auth.role()') IS NULL THEN
        CREATE FUNCTION auth.role() RETURNS text AS $function$
          SELECT NULLIF(current_setting('request.jwt.claims', true)::jsonb ->> 'role', '');
        $function$ LANGUAGE sql STABLE;
      END IF;
    END $migration$;
    """)

    # 2. RLS Helper Functions
    op.execute("""
    CREATE OR REPLACE FUNCTION is_current_user(target_user_id uuid) RETURNS boolean AS $$
      SELECT target_user_id = auth.uid();
    $$ LANGUAGE sql STABLE;

    CREATE OR REPLACE FUNCTION is_tenant_member(target_tenant_id uuid) RETURNS boolean AS $$
      SELECT EXISTS (
        SELECT 1 FROM memberships
        WHERE tenant_id = target_tenant_id
          AND user_id = auth.uid()
          AND status = 'active'
      );
    $$ LANGUAGE sql STABLE SECURITY DEFINER;

    CREATE OR REPLACE FUNCTION is_tenant_owner(target_tenant_id uuid) RETURNS boolean AS $$
      SELECT EXISTS (
        SELECT 1 FROM memberships
        WHERE tenant_id = target_tenant_id
          AND user_id = auth.uid()
          AND role = 'owner'
          AND status = 'active'
      );
    $$ LANGUAGE sql STABLE SECURITY DEFINER;
    """)

    # 3. Enable RLS
    tables = [
        "profiles", "memberships", "invitations", "user_settings",
        "categories", "research_goals", "topic_slots", "topic_plans", "topic_plan_items",
        "historical_pointers", "papers", "daily_lists", "daily_list_items",
        "triage_decisions", "exclusions", "reports", "report_signals",
        "report_contribution_tags", "ratings", "compressed_signals",
        "weekly_digests", "monthly_insights", "job_queue", "job_attempts",
        "job_events", "notifications", "notification_deliveries",
        "device_registrations", "audit_log", "quota_usage_log",
        "llm_call_log", "training_examples", "embeddings",
        "model_registry", "model_metrics", "model_assignments",
        "score_explanations"
    ]
    
    for t in tables:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY;")

    # 4. Baseline Policies
    # Allow select for own user_id on all tenant tables (except memberships/invitations which have special rules)
    user_owned_tables = [t for t in tables if t not in ('memberships', 'invitations', 'job_attempts', 'job_events', 'notification_deliveries', 'model_metrics', 'notifications')]
    for t in user_owned_tables:
        op.execute(f"CREATE POLICY select_own ON {t} FOR SELECT USING (is_current_user(user_id));")
        op.execute(f"CREATE POLICY insert_own ON {t} FOR INSERT WITH CHECK (is_current_user(user_id));")
        op.execute(f"CREATE POLICY update_own ON {t} FOR UPDATE USING (is_current_user(user_id));")
        op.execute(f"CREATE POLICY delete_own ON {t} FOR DELETE USING (is_current_user(user_id));")

    # notifications
    op.execute("CREATE POLICY select_own ON notifications FOR SELECT USING (is_current_user(user_id));")

    # memberships: users can read their own, owners can read all in tenant
    op.execute("CREATE POLICY select_memberships ON memberships FOR SELECT USING (is_current_user(user_id) OR is_tenant_owner(tenant_id));")
    
    # invitations: only owners can read
    op.execute("CREATE POLICY select_invitations ON invitations FOR SELECT USING (is_tenant_owner(tenant_id));")
    
    # notifications: allow UPDATE for read_at
    op.execute("CREATE POLICY update_notifications ON notifications FOR UPDATE USING (is_current_user(user_id));")

def downgrade() -> None:
    pass
