"""Persist idempotent one-day inactivity autonomous-generation state."""

from alembic import op


revision = "f134t10"
down_revision = "f134t09"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    CREATE TABLE inactivity_generation_runs (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL,
      user_id uuid NOT NULL,
      local_date date NOT NULL,
      status text NOT NULL CHECK (status IN ('running','skipped','empty','selected','notified')),
      correlation_id uuid,
      created_at timestamptz NOT NULL DEFAULT now(),
      updated_at timestamptz NOT NULL DEFAULT now(),
      version integer NOT NULL DEFAULT 1,
      UNIQUE (tenant_id, user_id, local_date)
    );
    CREATE TABLE inactivity_generation_items (
      id uuid PRIMARY KEY,
      run_id uuid NOT NULL REFERENCES inactivity_generation_runs(id) ON DELETE CASCADE,
      tenant_id uuid NOT NULL,
      user_id uuid NOT NULL,
      paper_id uuid NOT NULL REFERENCES papers(id),
      selected boolean NOT NULL,
      selection_rank integer NULL CHECK (selection_rank IS NULL OR selection_rank BETWEEN 1 AND 4),
      rationale text NOT NULL CHECK (char_length(rationale) BETWEEN 1 AND 280),
      report_job_id uuid NULL REFERENCES job_queue(job_id) DEFERRABLE INITIALLY DEFERRED,
      created_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE (run_id, paper_id),
      CHECK ((selected AND selection_rank IS NOT NULL AND report_job_id IS NOT NULL)
          OR (NOT selected AND selection_rank IS NULL AND report_job_id IS NULL))
    );
    CREATE INDEX idx_inactivity_generation_items_run_selected
      ON inactivity_generation_items(run_id, selected, selection_rank);
    ALTER TABLE inactivity_generation_runs ENABLE ROW LEVEL SECURITY;
    ALTER TABLE inactivity_generation_items ENABLE ROW LEVEL SECURITY;
    CREATE POLICY select_own ON inactivity_generation_runs FOR SELECT USING (is_current_user(user_id));
    CREATE POLICY insert_own ON inactivity_generation_runs FOR INSERT WITH CHECK (is_current_user(user_id));
    CREATE POLICY update_own ON inactivity_generation_runs FOR UPDATE USING (is_current_user(user_id));
    CREATE POLICY delete_own ON inactivity_generation_runs FOR DELETE USING (is_current_user(user_id));
    CREATE POLICY select_own ON inactivity_generation_items FOR SELECT USING (is_current_user(user_id));
    CREATE POLICY insert_own ON inactivity_generation_items FOR INSERT WITH CHECK (is_current_user(user_id));
    CREATE POLICY update_own ON inactivity_generation_items FOR UPDATE USING (is_current_user(user_id));
    CREATE POLICY delete_own ON inactivity_generation_items FOR DELETE USING (is_current_user(user_id));
    """)


def downgrade():
    op.execute("DROP TABLE IF EXISTS inactivity_generation_items")
    op.execute("DROP TABLE IF EXISTS inactivity_generation_runs")
