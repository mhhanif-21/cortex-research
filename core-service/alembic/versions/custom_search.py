"""Add custom search session and candidate tables for on-demand paper discovery."""

from alembic import op

revision = "f134t16"
down_revision = "f134t14"
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.execute("""
    CREATE TABLE custom_search_sessions (
        id              uuid PRIMARY KEY,
        tenant_id       uuid NOT NULL,
        user_id         uuid NOT NULL,
        category_key    text NOT NULL,
        category_name   text NOT NULL,
        max_results     integer NOT NULL CHECK (max_results BETWEEN 1 AND 10),
        status          text NOT NULL CHECK (status IN ('active', 'completed', 'expired')),
        correlation_id  uuid,
        created_at      timestamptz NOT NULL DEFAULT now(),
        updated_at      timestamptz NOT NULL DEFAULT now(),
        version         integer NOT NULL DEFAULT 1
    );
    CREATE INDEX idx_custom_search_sessions_scope ON custom_search_sessions(tenant_id, user_id, created_at DESC);

    CREATE TABLE custom_search_candidates (
        id              uuid PRIMARY KEY,
        session_id      uuid NOT NULL REFERENCES custom_search_sessions(id) ON DELETE CASCADE,
        tenant_id       uuid NOT NULL,
        user_id         uuid NOT NULL,
        arxiv_id        text NOT NULL,
        source_revision text NOT NULL,
        title           text NOT NULL,
        authors         jsonb NOT NULL,
        abstract_en     text NOT NULL,
        abstract_id     text,
        published_at    timestamptz NOT NULL,
        source_url      text NOT NULL,
        search_rank     integer NOT NULL CHECK (search_rank > 0),
        has_html_source boolean NOT NULL DEFAULT false,
        user_action     text CHECK (user_action IN ('selected', 'skipped')),
        created_at      timestamptz NOT NULL DEFAULT now(),
        UNIQUE (session_id, arxiv_id, source_revision)
    );
    CREATE INDEX idx_custom_search_candidates_session ON custom_search_candidates(session_id, search_rank, id);
    CREATE INDEX idx_custom_search_candidates_exclusion ON custom_search_candidates(tenant_id, user_id, arxiv_id);
    """)

def downgrade() -> None:
    op.execute("""
    DROP TABLE IF EXISTS custom_search_candidates;
    DROP TABLE IF EXISTS custom_search_sessions;
    """)
