"""Menambahkan status keputusan, publikasi harian, dan metrik arXiv tahan lama."""

from alembic import op


revision = "b8fase2runtime01"
down_revision = "b7arxivcount01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Menerapkan kolom keputusan dan timestamp runtime lintas domain."""
    op.execute("""
        ALTER TABLE papers
            ADD COLUMN decision text NOT NULL DEFAULT 'undecided',
            ADD COLUMN decision_actor text NOT NULL DEFAULT 'unknown',
            ADD COLUMN decided_at timestamptz,
            ADD COLUMN report_generated_at timestamptz;

        ALTER TABLE daily_list_items
            ADD COLUMN decision text NOT NULL DEFAULT 'undecided',
            ADD COLUMN decision_actor text NOT NULL DEFAULT 'unknown',
            ADD COLUMN decided_at timestamptz;

        ALTER TABLE daily_lists
            ADD COLUMN available_at timestamptz,
            ADD COLUMN expires_at timestamptz,
            ADD COLUMN finalized_at timestamptz,
            ADD COLUMN finalized_by text;

        ALTER TABLE custom_search_sessions
            ADD COLUMN finalized_at timestamptz,
            ADD COLUMN finalized_by text;

        ALTER TABLE custom_search_candidates
            ADD COLUMN decision text NOT NULL DEFAULT 'undecided',
            ADD COLUMN decision_actor text NOT NULL DEFAULT 'unknown',
            ADD COLUMN decided_at timestamptz;

        ALTER TABLE arxiv_daily_counts
            ADD COLUMN announcement_date date,
            ADD COLUMN source_timezone text NOT NULL DEFAULT 'America/New_York',
            ADD COLUMN category_counts jsonb NOT NULL DEFAULT '{}'::jsonb,
            ADD COLUMN data_status text NOT NULL DEFAULT 'unavailable',
            ADD COLUMN last_success_at timestamptz;

        ALTER TABLE papers
            ADD CONSTRAINT ck_papers_decision CHECK (decision IN ('selected','rejected','skipped','undecided')),
            ADD CONSTRAINT ck_papers_decision_actor CHECK (decision_actor IN ('user','llm','unknown'));
        ALTER TABLE daily_list_items
            ADD CONSTRAINT ck_daily_list_items_decision CHECK (decision IN ('selected','rejected','skipped','undecided')),
            ADD CONSTRAINT ck_daily_list_items_decision_actor CHECK (decision_actor IN ('user','llm','unknown'));
        ALTER TABLE custom_search_candidates
            ADD CONSTRAINT ck_custom_search_candidates_decision CHECK (decision IN ('selected','rejected','undecided')),
            ADD CONSTRAINT ck_custom_search_candidates_decision_actor CHECK (decision_actor IN ('user','unknown'));
    """)

    op.execute("""
        WITH successful_reports AS (
            SELECT tenant_id, user_id, paper_id,
                   min(COALESCE(generated_at, created_at, updated_at)) AS first_generated_at
            FROM reports
            WHERE status = 'report_ready'
            GROUP BY tenant_id, user_id, paper_id
        )
        UPDATE papers p
        SET report_generated_at = successful_reports.first_generated_at
        FROM successful_reports
        WHERE p.id = successful_reports.paper_id
          AND p.tenant_id=successful_reports.tenant_id
          AND p.user_id=successful_reports.user_id
          AND p.report_generated_at IS NULL;

        -- created_at menjadi bukti publikasi jika daftar lama sudah memiliki item.
        -- Daftar kosong memakai jadwal lokal sebagai fallback konservatif.
        UPDATE daily_lists dl
        SET available_at = COALESCE(
                dl.available_at,
                (SELECT dl.created_at WHERE EXISTS (
                    SELECT 1 FROM daily_list_items item
                    WHERE item.daily_list_id=dl.id AND item.tenant_id=dl.tenant_id
                      AND item.user_id=dl.user_id
                )),
                ((dl.local_date + COALESCE((
                    SELECT settings.fetch_time FROM user_settings settings
                    WHERE settings.tenant_id = dl.tenant_id AND settings.user_id = dl.user_id
                ), time '06:00')) AT TIME ZONE COALESCE((
                    SELECT settings.timezone FROM user_settings settings
                    WHERE settings.tenant_id = dl.tenant_id AND settings.user_id = dl.user_id
                ), 'Asia/Jakarta'))
            )
        WHERE dl.available_at IS NULL OR dl.expires_at IS NULL;

        UPDATE daily_lists
        SET expires_at=available_at + interval '24 hours'
        WHERE expires_at IS NULL AND available_at IS NOT NULL;
    """)

    op.execute("""
        WITH finalizations AS (
            SELECT DISTINCT ON (tenant_id, user_id, entity_id)
                   tenant_id, user_id, entity_id, metadata, created_at
            FROM audit_log
            WHERE event_type='daily_list_manual_finalized'
              AND entity_type='daily_list'
              AND entity_id ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
              AND jsonb_typeof(metadata->'selected_paper_ids')='array'
            ORDER BY tenant_id, user_id, entity_id, created_at DESC, id DESC
        ), selected_ids AS (
            SELECT f.tenant_id, f.user_id, f.entity_id AS list_id, f.created_at,
                   value #>> '{}' AS paper_id
            FROM finalizations f
            CROSS JOIN LATERAL jsonb_array_elements(f.metadata->'selected_paper_ids') value
            WHERE value #>> '{}' ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
        ), proven_daily_items AS (
            SELECT item.tenant_id, item.user_id, item.paper_id, item.daily_list_id,
                   CASE WHEN selected.paper_id IS NULL THEN 'rejected' ELSE 'selected' END AS decision,
                   final.created_at AS decided_at
            FROM daily_list_items item
            JOIN finalizations final
              ON item.tenant_id=final.tenant_id AND item.user_id=final.user_id
             AND item.daily_list_id::text=final.entity_id
            LEFT JOIN selected_ids selected
              ON selected.tenant_id=item.tenant_id AND selected.user_id=item.user_id
             AND selected.list_id=final.entity_id AND selected.paper_id=item.paper_id::text
        )
        UPDATE daily_list_items item
        SET decision=proof.decision, decision_actor='user', decided_at=proof.decided_at
        FROM proven_daily_items proof
        WHERE item.tenant_id=proof.tenant_id AND item.user_id=proof.user_id
          AND item.paper_id=proof.paper_id AND item.daily_list_id=proof.daily_list_id;

        WITH finalized_lists AS (
            SELECT DISTINCT ON (tenant_id,user_id,entity_id)
                   tenant_id,user_id,entity_id,created_at
            FROM audit_log
            WHERE event_type='daily_list_manual_finalized' AND entity_type='daily_list'
              AND entity_id ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
              AND jsonb_typeof(metadata->'selected_paper_ids')='array'
            ORDER BY tenant_id,user_id,entity_id,created_at DESC,id DESC
        )
        UPDATE daily_lists list
        SET finalized_at=proof.created_at, finalized_by='user'
        FROM finalized_lists proof
        WHERE list.id::text=proof.entity_id AND list.tenant_id=proof.tenant_id
          AND list.user_id=proof.user_id;

        WITH finalized_sessions AS (
            SELECT DISTINCT ON (tenant_id,user_id,entity_id)
                   tenant_id,user_id,entity_id,metadata,created_at
            FROM audit_log
            WHERE event_type='custom_search_finalized' AND entity_type='custom_search_session'
              AND entity_id ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
              AND jsonb_typeof(metadata->'selected_candidate_ids')='array'
            ORDER BY tenant_id,user_id,entity_id,created_at DESC,id DESC
        )
        UPDATE custom_search_sessions target_session
        SET finalized_at=proof.created_at, finalized_by='user', status='completed'
        FROM finalized_sessions proof
        WHERE target_session.id::text=proof.entity_id AND target_session.tenant_id=proof.tenant_id
          AND target_session.user_id=proof.user_id;

        WITH finalized_sessions AS (
            SELECT DISTINCT ON (tenant_id,user_id,entity_id)
                   tenant_id,user_id,entity_id,metadata,created_at
            FROM audit_log
            WHERE event_type='custom_search_finalized' AND entity_type='custom_search_session'
              AND entity_id ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
              AND jsonb_typeof(metadata->'selected_candidate_ids')='array'
            ORDER BY tenant_id,user_id,entity_id,created_at DESC,id DESC
        ), candidate_decisions AS (
            SELECT candidate.id AS candidate_id, candidate.tenant_id, candidate.user_id,
                   candidate.session_id, candidate.arxiv_id, candidate.source_revision,
                   CASE WHEN selected.id IS NULL THEN 'rejected' ELSE 'selected' END AS decision,
                   final.created_at AS decided_at
            FROM finalized_sessions final
            JOIN custom_search_candidates candidate
              ON candidate.session_id::text=final.entity_id
             AND candidate.tenant_id=final.tenant_id AND candidate.user_id=final.user_id
            LEFT JOIN LATERAL (
                SELECT candidate_id AS id
                FROM jsonb_array_elements_text(final.metadata->'selected_candidate_ids') AS ids(candidate_id)
                WHERE candidate_id ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
                  AND candidate_id=candidate.id::text
                LIMIT 1
            ) selected ON true
        )
        UPDATE custom_search_candidates candidate
        SET decision=proof.decision, decision_actor='user', decided_at=proof.decided_at,
            user_action=CASE WHEN proof.decision='selected' THEN 'selected' ELSE 'skipped' END
        FROM candidate_decisions proof
        WHERE candidate.id=proof.candidate_id AND candidate.tenant_id=proof.tenant_id
          AND candidate.user_id=proof.user_id;

        WITH proven_paper_events AS (
            SELECT id,tenant_id,user_id,entity_id,
                   CASE event_type WHEN 'inactivity_selected' THEN 'selected'
                                   WHEN 'inactivity_returned' THEN 'skipped'
                                   WHEN 'triage_undone' THEN 'undecided'
                                   WHEN 'triage_applied' THEN CASE reason WHEN 'accept' THEN 'selected' WHEN 'reject' THEN 'rejected' ELSE 'undecided' END
                                   WHEN 'report_requested' THEN 'selected'
                                   WHEN 'manual_arxiv_submitted' THEN CASE reason WHEN 'accept' THEN 'selected' ELSE 'undecided' END
                   END AS decision,
                   CASE WHEN event_type IN ('inactivity_selected','inactivity_returned') THEN 'llm'
                        WHEN event_type='triage_undone' OR (event_type='triage_applied' AND reason='defer') THEN 'unknown'
                        ELSE 'user' END AS actor,
                   created_at
            FROM audit_log
            WHERE entity_type='paper'
              AND entity_id ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
              AND event_type IN ('inactivity_selected','inactivity_returned','triage_applied','triage_undone','manual_arxiv_submitted','report_requested')
              AND (event_type NOT IN ('triage_applied','manual_arxiv_submitted')
                   OR reason IN ('accept','reject','defer'))
              AND (event_type <> 'report_requested' OR metadata->>'source'='daily_list_batch')
        ), latest_events AS (
            SELECT DISTINCT ON (tenant_id,user_id,entity_id) *
            FROM proven_paper_events
            ORDER BY tenant_id,user_id,entity_id,created_at DESC,id DESC
        )
        UPDATE papers paper
        SET decision=event.decision, decision_actor=event.actor, decided_at=event.created_at
        FROM latest_events event
        WHERE paper.id::text=event.entity_id AND paper.tenant_id=event.tenant_id
          AND paper.user_id=event.user_id;

        WITH latest_daily AS (
            SELECT DISTINCT ON (tenant_id,user_id,paper_id) tenant_id,user_id,paper_id,decision,decision_actor,decided_at
            FROM daily_list_items WHERE decision <> 'undecided'
            ORDER BY tenant_id,user_id,paper_id,decided_at DESC,id DESC
        )
        UPDATE papers paper
        SET decision=item.decision, decision_actor=item.decision_actor, decided_at=item.decided_at
        FROM latest_daily item
        WHERE paper.id=item.paper_id AND paper.tenant_id=item.tenant_id AND paper.user_id=item.user_id
          AND (paper.decided_at IS NULL OR paper.decided_at <= item.decided_at);

        WITH latest_custom AS (
            SELECT DISTINCT ON (tenant_id,user_id,arxiv_id,source_revision) tenant_id,user_id,arxiv_id,source_revision,decision,decision_actor,decided_at
            FROM custom_search_candidates WHERE decision <> 'undecided'
            ORDER BY tenant_id,user_id,arxiv_id,source_revision,decided_at DESC,id DESC
        )
        UPDATE papers paper
        SET decision=CASE candidate.decision WHEN 'selected' THEN 'selected' ELSE 'rejected' END,
            decision_actor=candidate.decision_actor, decided_at=candidate.decided_at
        FROM latest_custom candidate
        WHERE paper.tenant_id=candidate.tenant_id AND paper.user_id=candidate.user_id
          AND paper.arxiv_id=candidate.arxiv_id AND paper.source_revision=candidate.source_revision
          AND (paper.decided_at IS NULL OR paper.decided_at <= candidate.decided_at);
    """)

    op.execute("""
        CREATE FUNCTION set_daily_list_publication_window() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE
            daily_time time;
            daily_timezone text;
        BEGIN
            IF NEW.available_at IS NULL OR NEW.expires_at IS NULL THEN
                SELECT COALESCE(settings.fetch_time, time '06:00'),
                       COALESCE(settings.timezone, 'Asia/Jakarta')
                INTO daily_time, daily_timezone
                FROM (SELECT 1) seed
                LEFT JOIN user_settings settings
                  ON settings.tenant_id = NEW.tenant_id AND settings.user_id = NEW.user_id;
                IF NEW.available_at IS NULL THEN
                    NEW.available_at := (NEW.local_date + daily_time) AT TIME ZONE daily_timezone;
                END IF;
                IF NEW.expires_at IS NULL THEN
                    NEW.expires_at := NEW.available_at + interval '24 hours';
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$;
        CREATE TRIGGER daily_list_publication_window_before_insert
            BEFORE INSERT ON daily_lists
            FOR EACH ROW EXECUTE FUNCTION set_daily_list_publication_window();
    """)

    op.execute("""
        CREATE FUNCTION preserve_successful_report_timestamp() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE
            success_time timestamptz;
        BEGIN
            IF NEW.status IS DISTINCT FROM 'report_ready' THEN
                RETURN NEW;
            END IF;
            success_time := COALESCE(NEW.generated_at, NEW.created_at, statement_timestamp());
            UPDATE papers
            SET report_generated_at = CASE
                    WHEN report_generated_at IS NULL OR report_generated_at > success_time
                        THEN success_time
                    ELSE report_generated_at
                END,
                updated_at = statement_timestamp(),
                version = version + 1
            WHERE id = NEW.paper_id AND tenant_id = NEW.tenant_id AND user_id = NEW.user_id
              AND (report_generated_at IS NULL OR report_generated_at > success_time);
            RETURN NEW;
        END;
        $$;
        CREATE TRIGGER reports_success_timestamp_after_insert
            AFTER INSERT ON reports
            FOR EACH ROW EXECUTE FUNCTION preserve_successful_report_timestamp();
        CREATE TRIGGER reports_success_timestamp_after_update
            AFTER UPDATE OF status, generated_at, paper_id ON reports
            FOR EACH ROW EXECUTE FUNCTION preserve_successful_report_timestamp();
    """)


def downgrade() -> None:
    """Menghapus trigger, fungsi, dan kolom yang ditambahkan oleh migrasi ini."""
    op.execute("""
        DROP TRIGGER IF EXISTS reports_success_timestamp_after_update ON reports;
        DROP TRIGGER IF EXISTS reports_success_timestamp_after_insert ON reports;
        DROP FUNCTION IF EXISTS preserve_successful_report_timestamp();
        DROP TRIGGER IF EXISTS daily_list_publication_window_before_insert ON daily_lists;
        DROP FUNCTION IF EXISTS set_daily_list_publication_window();

        ALTER TABLE arxiv_daily_counts
            DROP COLUMN IF EXISTS last_success_at,
            DROP COLUMN IF EXISTS data_status,
            DROP COLUMN IF EXISTS category_counts,
            DROP COLUMN IF EXISTS source_timezone,
            DROP COLUMN IF EXISTS announcement_date;
        ALTER TABLE custom_search_candidates
            DROP COLUMN IF EXISTS decided_at,
            DROP COLUMN IF EXISTS decision_actor,
            DROP COLUMN IF EXISTS decision;
        ALTER TABLE custom_search_sessions
            DROP COLUMN IF EXISTS finalized_by,
            DROP COLUMN IF EXISTS finalized_at;
        ALTER TABLE daily_lists
            DROP COLUMN IF EXISTS finalized_by,
            DROP COLUMN IF EXISTS finalized_at,
            DROP COLUMN IF EXISTS expires_at,
            DROP COLUMN IF EXISTS available_at;
        ALTER TABLE daily_list_items
            DROP COLUMN IF EXISTS decided_at,
            DROP COLUMN IF EXISTS decision_actor,
            DROP COLUMN IF EXISTS decision;
        ALTER TABLE papers
            DROP COLUMN IF EXISTS report_generated_at,
            DROP COLUMN IF EXISTS decided_at,
            DROP COLUMN IF EXISTS decision_actor,
            DROP COLUMN IF EXISTS decision;
    """)
