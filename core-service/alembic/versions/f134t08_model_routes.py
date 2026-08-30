"""Persist owner-scoped Gemini route snapshots, attempts, and quota units."""
from alembic import op

revision = "f134t08"
down_revision = "f134t06"
branch_labels = None
depends_on = None

def upgrade():
    op.execute("""
    CREATE EXTENSION IF NOT EXISTS pgcrypto;
    CREATE TABLE model_routes (
      id uuid PRIMARY KEY, tenant_id uuid NOT NULL, user_id uuid NOT NULL,
      route_key text NOT NULL,
      models jsonb NOT NULL,
      version integer NOT NULL DEFAULT 1 CHECK (version > 0),
      created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
      CONSTRAINT uq_model_routes_scope_key UNIQUE (tenant_id,user_id,route_key),
      CONSTRAINT ck_model_routes_key CHECK (route_key IN (
        'daily.ranking','inactivity.final_selection','triage.proxy_interest_score','translation.fallback_batch',
        'category.description_suggestion','category.similarity_warning','report.content_plan','report.structure_plan',
        'report.write','report.evaluate','report.repair','report.signal')),
      CONSTRAINT ck_model_routes_models CHECK (
        jsonb_typeof(models) = 'array' AND jsonb_array_length(models) = 4 AND
        models ?& ARRAY['gemini-3.5-flash-lite','gemini-3.5-flash','gemini-3.6-flash','gemini-3.7-flash']
      )
    );
    CREATE INDEX idx_model_routes_scope_version ON model_routes(tenant_id,user_id,version);
    ALTER TABLE llm_call_log ADD COLUMN IF NOT EXISTS job_id uuid;
    ALTER TABLE llm_call_log ADD COLUMN IF NOT EXISTS route_key text;
    ALTER TABLE llm_call_log ADD COLUMN IF NOT EXISTS route_version integer;
    ALTER TABLE llm_call_log ADD COLUMN IF NOT EXISTS call_id uuid;
    ALTER TABLE llm_call_log ADD COLUMN IF NOT EXISTS parent_call_id uuid;
    ALTER TABLE llm_call_log ADD COLUMN IF NOT EXISTS attempt integer;
    ALTER TABLE llm_call_log ADD COLUMN IF NOT EXISTS failure_kind text;
    ALTER TABLE llm_call_log ADD COLUMN IF NOT EXISTS schema_result text;
    ALTER TABLE llm_call_log ADD COLUMN IF NOT EXISTS input_hash text;
    ALTER TABLE llm_call_log ADD COLUMN IF NOT EXISTS output_hash text;
    ALTER TABLE llm_call_log ADD COLUMN IF NOT EXISTS cost_units integer NOT NULL DEFAULT 1;
    CREATE INDEX idx_llm_call_log_scope_job ON llm_call_log(tenant_id,user_id,job_id,created_at);
    CREATE INDEX idx_quota_usage_scope_period ON quota_usage_log(tenant_id,user_id,capability,period_start);
    """)
    op.execute("""
    INSERT INTO model_routes(id,tenant_id,user_id,route_key,models)
    SELECT gen_random_uuid(), m.tenant_id, m.user_id, keys.route_key,
           '["gemini-3.5-flash-lite","gemini-3.5-flash","gemini-3.6-flash","gemini-3.7-flash"]'::jsonb
    FROM memberships m
    CROSS JOIN (VALUES
      ('daily.ranking'),('inactivity.final_selection'),('triage.proxy_interest_score'),('translation.fallback_batch'),
      ('category.description_suggestion'),('category.similarity_warning'),('report.content_plan'),('report.structure_plan'),
      ('report.write'),('report.evaluate'),('report.repair'),('report.signal')
    ) AS keys(route_key)
    WHERE m.role='owner' AND m.status='active'
    ON CONFLICT (tenant_id,user_id,route_key) DO NOTHING;
    """)

def downgrade():
    op.execute("DROP TABLE IF EXISTS model_routes")
