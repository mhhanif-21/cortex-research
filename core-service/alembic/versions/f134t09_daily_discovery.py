"""Persist the durable daily discovery handoff between Worker jobs."""
from alembic import op


revision = "f134t09"
down_revision = "f134t08"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    CREATE TABLE daily_discovery_runs (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL,
      user_id uuid NOT NULL,
      local_date date NOT NULL,
      status text NOT NULL CHECK (status IN ('fetching','fetched','ranked')),
      correlation_id uuid,
      created_at timestamptz NOT NULL DEFAULT now(),
      updated_at timestamptz NOT NULL DEFAULT now(),
      version integer NOT NULL DEFAULT 1,
      UNIQUE (tenant_id, user_id, local_date)
    );
    CREATE TABLE daily_discovery_candidates (
      id uuid PRIMARY KEY,
      run_id uuid NOT NULL REFERENCES daily_discovery_runs(id) ON DELETE CASCADE,
      tenant_id uuid NOT NULL,
      user_id uuid NOT NULL,
      topic_slot_id uuid NOT NULL REFERENCES topic_slots(id),
      search_mode text NOT NULL CHECK (search_mode IN ('current_day','fallback')),
      window_start timestamptz NOT NULL,
      window_end timestamptz NOT NULL,
      arxiv_id text NOT NULL,
      source_revision text NOT NULL,
      title text NOT NULL,
      authors jsonb NOT NULL,
      abstract_en text NOT NULL,
      source_url text NOT NULL,
      published_at timestamptz NOT NULL,
      search_rank integer NOT NULL CHECK (search_rank > 0),
      created_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE (run_id, arxiv_id, source_revision)
    );
    CREATE INDEX idx_daily_discovery_candidates_scope_slot
      ON daily_discovery_candidates(run_id, topic_slot_id, search_rank, id);
    ALTER TABLE daily_discovery_runs ENABLE ROW LEVEL SECURITY;
    ALTER TABLE daily_discovery_candidates ENABLE ROW LEVEL SECURITY;
    CREATE POLICY select_own ON daily_discovery_runs FOR SELECT USING (is_current_user(user_id));
    CREATE POLICY insert_own ON daily_discovery_runs FOR INSERT WITH CHECK (is_current_user(user_id));
    CREATE POLICY update_own ON daily_discovery_runs FOR UPDATE USING (is_current_user(user_id));
    CREATE POLICY delete_own ON daily_discovery_runs FOR DELETE USING (is_current_user(user_id));
    CREATE POLICY select_own ON daily_discovery_candidates FOR SELECT USING (is_current_user(user_id));
    CREATE POLICY insert_own ON daily_discovery_candidates FOR INSERT WITH CHECK (is_current_user(user_id));
    CREATE POLICY update_own ON daily_discovery_candidates FOR UPDATE USING (is_current_user(user_id));
    CREATE POLICY delete_own ON daily_discovery_candidates FOR DELETE USING (is_current_user(user_id));
    """)


def downgrade():
    op.execute("DROP TABLE IF EXISTS daily_discovery_candidates")
    op.execute("DROP TABLE IF EXISTS daily_discovery_runs")
