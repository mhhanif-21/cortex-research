"""initial_schema

Revision ID: d8c09ae63ea8
Revises: 
Create Date: 2026-08-04 23:45:33.407761

"""
from typing import Sequence, Union
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'd8c09ae63ea8'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Schema setup
    op.execute("CREATE SCHEMA IF NOT EXISTS auth;")
    op.execute("CREATE EXTENSION IF NOT EXISTS citext;")
    op.execute("CREATE EXTENSION IF NOT EXISTS vector;")

    # Supabase owns auth.users through supabase_admin. A plain CREATE TABLE
    # is rejected when this migration runs with the local postgres role even
    # though the managed table already exists. Keep the mock only for the
    # standalone PostgreSQL test database where auth.users is absent.
    op.execute('''
    DO $$
    BEGIN
        IF NOT EXISTS (
            SELECT 1
            FROM information_schema.tables
            WHERE table_schema = 'auth' AND table_name = 'users'
        ) THEN
            CREATE TABLE auth.users (
                id uuid PRIMARY KEY,
                email citext UNIQUE
            );
        END IF;
    END $$;
    ''')

    # ENUMs
    op.execute("CREATE TYPE membership_role AS ENUM ('owner', 'guest');")
    op.execute("CREATE TYPE membership_status AS ENUM ('active', 'revoked', 'pending');")
    op.execute("CREATE TYPE invitation_status AS ENUM ('pending', 'accepted', 'revoked', 'expired');")
    op.execute("CREATE TYPE paper_status AS ENUM ('discovered', 'offered', 'pending_triage', 'accepted', 'deferred', 'rejected', 'processing', 'report_ready', 'report_failed');")
    op.execute("CREATE TYPE job_status AS ENUM ('queued', 'running', 'retryable', 'succeeded', 'failed', 'cancelled');")
    op.execute("CREATE TYPE model_lifecycle AS ENUM ('uploaded', 'quarantined', 'validated', 'registered', 'active', 'rolled_back', 'revoked', 'rejected');")
    
    # 2.1 Identity and access
    op.execute('''
    CREATE TABLE profiles (
        user_id uuid PRIMARY KEY REFERENCES auth.users(id),
        display_name text,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now()
    );
    
    CREATE TABLE memberships (
        id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        user_id uuid NOT NULL REFERENCES auth.users(id),
        role membership_role NOT NULL,
        status membership_status NOT NULL,
        invited_by uuid,
        joined_at timestamptz,
        revoked_at timestamptz,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1,
        UNIQUE (tenant_id, user_id)
    );
    CREATE INDEX idx_memberships_tenant_status ON memberships(tenant_id, status);

    CREATE TABLE invitations (
        id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        inviter_user_id uuid NOT NULL,
        email citext NOT NULL,
        token_hash text NOT NULL UNIQUE,
        status invitation_status NOT NULL,
        expires_at timestamptz NOT NULL,
        consumed_at timestamptz,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1
    );

    CREATE TABLE user_settings (
        id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        user_id uuid NOT NULL,
        timezone text NOT NULL DEFAULT 'UTC',
        fetch_time time NOT NULL,
        notification_time time NOT NULL,
        generation_config jsonb,
        personalization_config jsonb,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1,
        UNIQUE (tenant_id, user_id)
    );
    ''')

    # 2.2 Research config and discovery
    op.execute('''
    CREATE TABLE categories (
        id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        user_id uuid NOT NULL,
        name text NOT NULL,
        description text,
        is_locked boolean DEFAULT false,
        archived_at timestamptz,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1
    );
    CREATE UNIQUE INDEX idx_categories_active ON categories(user_id, lower(name)) WHERE archived_at IS NULL;

    CREATE TABLE research_goals (
        id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        user_id uuid NOT NULL,
        goal_text text NOT NULL,
        effective_from timestamptz NOT NULL,
        effective_to timestamptz,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1
    );

    CREATE TABLE topic_slots (
        id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        user_id uuid NOT NULL,
        category_id uuid REFERENCES categories(id),
        rank integer NOT NULL,
        is_active boolean DEFAULT true,
        temporary_pin boolean DEFAULT false,
        historical_pointer_month date,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1
    );
    CREATE UNIQUE INDEX idx_topic_slots_active ON topic_slots(user_id, rank) WHERE is_active = true;

    CREATE TABLE topic_plans (
        id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        user_id uuid NOT NULL,
        start_date date NOT NULL,
        end_date date NOT NULL,
        status text,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1,
        CHECK (start_date <= end_date)
    );

    CREATE TABLE topic_plan_items (
        id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        user_id uuid NOT NULL,
        plan_id uuid NOT NULL REFERENCES topic_plans(id),
        category_id uuid NOT NULL REFERENCES categories(id),
        rank integer NOT NULL,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1,
        UNIQUE (plan_id, category_id)
    );

    CREATE TABLE historical_pointers (
        id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        user_id uuid NOT NULL,
        topic_slot_id uuid NOT NULL REFERENCES topic_slots(id),
        current_month date,
        boundary_month date,
        completed boolean DEFAULT false,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1,
        UNIQUE (user_id, topic_slot_id)
    );

    CREATE TABLE papers (
        id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        user_id uuid NOT NULL,
        arxiv_id text NOT NULL,
        source_revision text NOT NULL,
        title text NOT NULL,
        authors jsonb,
        abstract_en text,
        abstract_id text,
        translation_status text,
        published_at timestamptz,
        status paper_status NOT NULL,
        abstract_hash text,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1,
        UNIQUE (tenant_id, arxiv_id, source_revision)
    );
    
    CREATE TABLE daily_lists (
        id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        user_id uuid NOT NULL,
        local_date date NOT NULL,
        status text,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1,
        UNIQUE (user_id, local_date)
    );

    CREATE TABLE daily_list_items (
        id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        user_id uuid NOT NULL,
        daily_list_id uuid NOT NULL REFERENCES daily_lists(id),
        paper_id uuid NOT NULL REFERENCES papers(id),
        topic_slot_id uuid REFERENCES topic_slots(id),
        rank integer,
        offered_at timestamptz,
        triage_state text,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1,
        UNIQUE (daily_list_id, paper_id)
    );

    CREATE TABLE triage_decisions (
        id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        user_id uuid NOT NULL,
        paper_id uuid NOT NULL REFERENCES papers(id),
        daily_list_item_id uuid REFERENCES daily_list_items(id),
        action text NOT NULL,
        interest_score smallint CHECK (interest_score >= 1 AND interest_score <= 10),
        score_source text,
        client_mutation_id text,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1,
        UNIQUE (user_id, client_mutation_id)
    );

    CREATE TABLE exclusions (
        id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        user_id uuid NOT NULL,
        paper_id uuid NOT NULL REFERENCES papers(id),
        reason text,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1,
        UNIQUE (user_id, paper_id)
    );
    ''')

    # 2.3 Reports
    op.execute('''
    CREATE TABLE reports (
        id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        user_id uuid NOT NULL,
        paper_id uuid NOT NULL REFERENCES papers(id),
        job_id uuid,
        content_markdown text,
        content_hash text,
        status text,
        generated_at timestamptz,
        deleted_at timestamptz,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1
    );
    CREATE UNIQUE INDEX idx_reports_active ON reports(user_id, paper_id) WHERE deleted_at IS NULL;

    CREATE TABLE report_signals (
        id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        user_id uuid NOT NULL,
        report_id uuid NOT NULL REFERENCES reports(id),
        schema_version text,
        signal_json jsonb,
        signal_hash text,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1,
        UNIQUE (report_id, schema_version)
    );

    CREATE TABLE report_contribution_tags (
        id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        user_id uuid NOT NULL,
        report_id uuid NOT NULL REFERENCES reports(id),
        dimension text,
        tag_code text,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1,
        UNIQUE (report_id, dimension, tag_code)
    );

    CREATE TABLE ratings (
        id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        user_id uuid NOT NULL,
        report_id uuid NOT NULL REFERENCES reports(id),
        score smallint CHECK (score >= 1 AND score <= 10),
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1,
        UNIQUE (user_id, report_id)
    );

    CREATE TABLE compressed_signals (
        id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        user_id uuid NOT NULL,
        report_id uuid NOT NULL REFERENCES reports(id),
        schema_version text,
        payload jsonb,
        source_refs jsonb,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1,
        UNIQUE (report_id, schema_version)
    );

    CREATE TABLE weekly_digests (
        id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        user_id uuid NOT NULL,
        period_start date NOT NULL,
        period_end date NOT NULL,
        timezone text,
        status text,
        payload jsonb,
        source_refs jsonb,
        schema_version text,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1,
        UNIQUE (user_id, period_start, period_end, schema_version)
    );

    CREATE TABLE monthly_insights (
        id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        user_id uuid NOT NULL,
        period_start date NOT NULL,
        period_end date NOT NULL,
        status text,
        payload jsonb,
        source_refs jsonb,
        schema_version text,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1,
        UNIQUE (user_id, period_start, period_end, schema_version)
    );
    ''')

    # 2.4 Queue
    op.execute('''
    CREATE TABLE job_queue (
        job_id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        user_id uuid NOT NULL,
        job_type text NOT NULL,
        business_key text,
        idempotency_key text,
        payload_ref text,
        contract_version text,
        status job_status NOT NULL,
        priority integer DEFAULT 0,
        attempt_count integer DEFAULT 0,
        next_attempt_at timestamptz,
        lease_owner text,
        lease_expires_at timestamptz,
        heartbeat_at timestamptz,
        correlation_id uuid,
        error_reason text,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1,
        UNIQUE (user_id, job_type, business_key, idempotency_key)
    );
    CREATE INDEX idx_job_queue_claimable ON job_queue(status, next_attempt_at) WHERE status IN ('queued', 'retryable');

    CREATE TABLE job_attempts (
        id uuid PRIMARY KEY,
        job_id uuid NOT NULL REFERENCES job_queue(job_id),
        attempt_number integer NOT NULL,
        started_at timestamptz,
        finished_at timestamptz,
        status job_status,
        error_code text,
        metrics jsonb,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1,
        UNIQUE (job_id, attempt_number)
    );

    CREATE TABLE job_events (
        id uuid PRIMARY KEY,
        job_id uuid NOT NULL REFERENCES job_queue(job_id),
        event_type text NOT NULL,
        payload jsonb,
        correlation_id uuid,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1
    );

    CREATE TABLE notifications (
        id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        user_id uuid NOT NULL,
        event_type text NOT NULL,
        title text,
        body text,
        deep_link text,
        read_at timestamptz,
        correlation_id uuid,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1
    );

    CREATE TABLE notification_deliveries (
        id uuid PRIMARY KEY,
        notification_id uuid NOT NULL REFERENCES notifications(id),
        device_id text NOT NULL,
        status text,
        attempt_count integer DEFAULT 0,
        next_attempt_at timestamptz,
        last_error text,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1,
        UNIQUE (notification_id, device_id)
    );

    CREATE TABLE device_registrations (
        id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        user_id uuid NOT NULL,
        device_id text NOT NULL,
        platform text,
        push_token text,
        last_seen_at timestamptz,
        disabled_at timestamptz,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1,
        UNIQUE (user_id, device_id)
    );

    CREATE TABLE audit_log (
        id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        user_id uuid NOT NULL,
        event_type text NOT NULL,
        entity_type text,
        entity_id text,
        reason text,
        metadata jsonb,
        correlation_id uuid,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1
    );

    CREATE TABLE quota_usage_log (
        id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        user_id uuid NOT NULL,
        capability text NOT NULL,
        provider text,
        period_start date NOT NULL,
        units integer NOT NULL,
        cost_minor integer,
        correlation_id uuid,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1
    );

    CREATE TABLE llm_call_log (
        id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        user_id uuid NOT NULL,
        call_type text,
        provider text,
        model text,
        prompt_hash text,
        response_hash text,
        schema_version text,
        status text,
        tokens_in integer,
        tokens_out integer,
        latency_ms integer,
        cost_minor integer,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1
    );
    ''')

    # 2.5 ML
    op.execute('''
    CREATE TABLE training_examples (
        id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        user_id uuid NOT NULL,
        paper_revision_id text,
        offered_at timestamptz,
        interest_score smallint CHECK (interest_score >= 1 AND interest_score <= 10),
        label_source text,
        label_definition_version text,
        abstract_text_hash text,
        embedding_model_version text,
        feature_schema_version text,
        deleted_at timestamptz,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1
    );

    CREATE TABLE embeddings (
        id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        user_id uuid NOT NULL,
        paper_revision_id text NOT NULL,
        embedding_model_version text,
        dimension integer,
        vector vector,
        source_hash text,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1,
        UNIQUE (user_id, paper_revision_id, embedding_model_version)
    );

    CREATE TABLE model_registry (
        id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        user_id uuid NOT NULL,
        artifact_id text,
        artifact_version text,
        format text,
        artifact_hash text UNIQUE,
        manifest_json jsonb,
        input_schema_version text,
        output_schema_version text,
        runtime_version text,
        lifecycle_state model_lifecycle,
        metrics_ref text,
        created_at timestamptz DEFAULT now(),
        revoked_at timestamptz,
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1
    );

    CREATE TABLE model_metrics (
        id uuid PRIMARY KEY,
        model_registry_id uuid NOT NULL REFERENCES model_registry(id),
        metric_name text NOT NULL,
        metric_value numeric,
        cohort text,
        sample_count integer,
        evaluation_ref text,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1,
        UNIQUE (model_registry_id, metric_name, cohort)
    );

    CREATE TABLE model_assignments (
        id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        user_id uuid NOT NULL,
        model_registry_id uuid NOT NULL REFERENCES model_registry(id),
        assigned_at timestamptz,
        active boolean DEFAULT true,
        previous_model_id uuid,
        reason text,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1
    );

    CREATE TABLE score_explanations (
        id uuid PRIMARY KEY,
        tenant_id uuid NOT NULL,
        user_id uuid NOT NULL,
        paper_revision_id text NOT NULL,
        model_registry_id uuid NOT NULL REFERENCES model_registry(id),
        explanation_json jsonb,
        created_at timestamptz DEFAULT now(),
        expires_at timestamptz,
        updated_at timestamptz DEFAULT now(),
        version integer DEFAULT 1
    );
    ''')

def downgrade() -> None:
    # Down migrations are intentionally not fully implemented per BDATA-001 forward-fix preference.
    # Expand-contract assumptions: Future schema changes must be additive (expand). 
    # Destructive changes (contract) are deferred until the new application version is fully deployed and verified.
    pass
