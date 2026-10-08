"""Persistence adapter for custom search sessions, candidates, and jobs."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

from core_service.infrastructure.custom_search_errors import CustomSearchError
from core_service.infrastructure.report_format_settings import resolve_pipeline_version


class AsyncpgCustomSearchRepository:
    """Tenant- and user-scoped custom search persistence adapter."""

    def __init__(self, pool: Any) -> None:
        self._pool = pool

    async def filter_candidates(
        self, tenant_id: str, user_id: str, arxiv_ids: list[str],
    ) -> set[str]:
        """Returns the set of arxiv_ids that should be excluded from results."""
        if not arxiv_ids:
            return set()

        tenant, user = UUID(tenant_id), UUID(user_id)
        async with self._pool.acquire() as conn:
            # Kandidat yang sudah pernah diinteraksi, ditampilkan, atau dikecualikan.
            papers_rows = await conn.fetch("""
                SELECT arxiv_id FROM papers
                WHERE tenant_id = $1 AND user_id = $2
                  AND arxiv_id = ANY($3)
                  AND status NOT IN ('offered', 'discovered')
            """, tenant, user, arxiv_ids)

            custom_rows = await conn.fetch("""
                SELECT DISTINCT arxiv_id FROM custom_search_candidates
                WHERE tenant_id = $1 AND user_id = $2
                  AND arxiv_id = ANY($3)
            """, tenant, user, arxiv_ids)

            exclusion_rows = await conn.fetch("""
                SELECT p.arxiv_id FROM exclusions e
                JOIN papers p ON p.id = e.paper_id
                WHERE e.tenant_id = $1 AND e.user_id = $2
                  AND p.arxiv_id = ANY($3)
            """, tenant, user, arxiv_ids)

            excluded = set()
            for r in papers_rows:
                excluded.add(r["arxiv_id"])
            for r in custom_rows:
                excluded.add(r["arxiv_id"])
            for r in exclusion_rows:
                excluded.add(r["arxiv_id"])
            return excluded

    async def save_session_and_candidates(
        self,
        *,
        tenant_id: str,
        user_id: str,
        session_id: UUID,
        category_key: str,
        category_name: str,
        max_results: int,
        candidates: list[dict],
    ) -> None:
        """Persist one active session and its ranked candidate rows in a single transaction."""
        tenant, user = UUID(tenant_id), UUID(user_id)
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute("""
                    INSERT INTO custom_search_sessions (
                        id, tenant_id, user_id, category_key, category_name,
                        max_results, status
                    ) VALUES ($1, $2, $3, $4, $5, $6, 'active')
                """, session_id, tenant, user, category_key, category_name, max_results)

                for rank, c in enumerate(candidates, start=1):
                    await conn.execute("""
                        INSERT INTO custom_search_candidates (
                            id, session_id, tenant_id, user_id, arxiv_id,
                            source_revision, title, authors, abstract_en,
                            published_at, source_url, search_rank, has_html_source, abstract_id
                        ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8::jsonb, $9, $10, $11, $12, true, $13)
                    """, c["candidate_id"], session_id, tenant, user,
                    c["arxiv_id"], c["revision"], c["title"],
                    json.dumps(c["authors"]), c["abstract_en"],
                    c["published_at"], c["source_url"], rank, c.get("abstract_id"))

    async def generate_reports(
        self,
        *,
        tenant_id: str,
        user_id: str,
        session_id: UUID,
        selected_candidate_ids: list[UUID],
        pipeline_version: str | None,
        correlation_id: UUID,
        idempotency_key: str,
    ) -> tuple[int, int, list[dict]]:
        """Generates report jobs for selected custom search candidates.

        QUOTA POLICY:
        Custom Search is an on-demand, user-selected paper discovery flow.
        Per product specifications, Custom Search does NOT deduct from the daily
        `quota_usage_log`. Instead, rate limits and backend resource starvation are
        prevented by enforcing staggered job execution delay (3 minutes spacing
        per paper in the queue via next_attempt_at).
        """
        tenant, user = UUID(tenant_id), UUID(user_id)
        generated_count = 0
        skipped_count = 0
        generated_papers: list[dict] = []

        async with self._pool.acquire() as conn:
            async with conn.transaction():
                session = await conn.fetchrow("""
                    SELECT status FROM custom_search_sessions
                    WHERE id = $1 AND tenant_id = $2 AND user_id = $3
                    FOR UPDATE
                """, session_id, tenant, user)
                if not session:
                    raise CustomSearchError("Sesi pencarian tidak ditemukan.")
                if session["status"] != "active":
                    raise CustomSearchError("Sesi pencarian sudah tidak aktif.")

                pipeline_version = await resolve_pipeline_version(
                    conn, tenant, user, pipeline_version
                )

                candidates = await conn.fetch("""
                    SELECT * FROM custom_search_candidates
                    WHERE session_id = $1
                    ORDER BY search_rank
                """, session_id)

                now = datetime.now(timezone.utc)
                selected_set = set(selected_candidate_ids)

                for c in candidates:
                    candidate_id = c["id"]
                    arxiv_id = c["arxiv_id"]
                    revision = c["source_revision"]

                    if candidate_id in selected_set:
                        await conn.execute(
                            "UPDATE custom_search_candidates SET user_action='selected' WHERE id=$1",
                            candidate_id,
                        )
                        existing = await conn.fetchrow("""
                            SELECT id FROM papers
                            WHERE tenant_id=$1 AND user_id=$2 AND arxiv_id=$3 AND source_revision=$4
                        """, tenant, user, arxiv_id, revision)
                        paper_id = existing["id"] if existing else uuid4()

                        if not existing:
                            abstract_hash = "sha256:" + hashlib.sha256(c["abstract_en"].encode()).hexdigest()
                            abstract_id = c.get("abstract_id")
                            tr_status = "azure_translate" if abstract_id else "translation_pending"
                            await conn.execute("""
                                INSERT INTO papers (
                                    id, tenant_id, user_id, arxiv_id, source_revision,
                                    title, authors, abstract_en, abstract_id, translation_status,
                                    published_at, status, abstract_hash
                                ) VALUES ($1,$2,$3,$4,$5,$6,$7::jsonb,$8,$9,$10,$11,'processing',$12)
                            """, paper_id, tenant, user, arxiv_id, revision,
                            c["title"], c["authors"], c["abstract_en"], abstract_id, tr_status,
                            c["published_at"], abstract_hash)
                        else:
                            await conn.execute("""
                                UPDATE papers SET status='processing', updated_at=now(), version=version+1
                                WHERE id=$1 AND tenant_id=$2 AND user_id=$3
                            """, paper_id, tenant, user)

                        await conn.execute("""
                            INSERT INTO triage_decisions (
                                id, tenant_id, user_id, paper_id, action,
                                interest_score, score_source, client_mutation_id
                            ) VALUES ($1,$2,$3,$4,'accept',8,'custom_search',$5)
                            ON CONFLICT(user_id, client_mutation_id) DO NOTHING
                        """, uuid4(), tenant, user, paper_id, f"{idempotency_key}_{candidate_id}")

                        # Job dijadwalkan bertahap 3 menit antar paper agar antrean stabil.
                        job_id = uuid4()
                        job_key = f"report:{pipeline_version}:{paper_id}"
                        ik = f"{idempotency_key}_{paper_id}"
                        delay_minutes = generated_count * 3
                        next_attempt_at = now + timedelta(minutes=delay_minutes)
                        await conn.execute("""
                            INSERT INTO job_queue (
                                job_id, tenant_id, user_id, job_type, business_key,
                                idempotency_key, contract_version, status, correlation_id,
                                next_attempt_at
                            ) VALUES ($1,$2,$3,'report_generation_v2',$4,$5,'core.v1','queued',$6,$7)
                            ON CONFLICT(user_id, job_type, business_key, idempotency_key)
                            DO UPDATE SET updated_at=job_queue.updated_at
                        """, job_id, tenant, user, job_key, ik, correlation_id, next_attempt_at)

                        await conn.execute("""
                            INSERT INTO audit_log (
                                id, tenant_id, user_id, event_type, entity_type,
                                entity_id, reason, metadata, correlation_id
                            ) VALUES ($1,$2,$3,'custom_search_selected','paper',$4,'custom_search_accept',$5::jsonb,$6)
                        """, uuid4(), tenant, user, str(paper_id),
                        json.dumps({"arxiv_id": arxiv_id, "revision": revision, "session_id": str(session_id)}),
                        correlation_id)

                        generated_count += 1
                        generated_papers.append({
                            "paper_id": str(paper_id),
                            "job_id": str(job_id),
                            "title": c["title"],
                        })
                    else:
                        await conn.execute(
                            "UPDATE custom_search_candidates SET user_action='skipped' WHERE id=$1",
                            candidate_id,
                        )
                        existing = await conn.fetchrow("""
                            SELECT id FROM papers
                            WHERE tenant_id=$1 AND user_id=$2 AND arxiv_id=$3 AND source_revision=$4
                        """, tenant, user, arxiv_id, revision)
                        if existing:
                            paper_id = existing["id"]
                        else:
                            paper_id = uuid4()
                            abstract_hash = "sha256:" + hashlib.sha256(c["abstract_en"].encode()).hexdigest()
                            abstract_id = c.get("abstract_id")
                            tr_status = "azure_translate" if abstract_id else "translation_pending"
                            await conn.execute("""
                                INSERT INTO papers (
                                    id, tenant_id, user_id, arxiv_id, source_revision,
                                    title, authors, abstract_en, abstract_id, translation_status,
                                    published_at, status, abstract_hash
                                ) VALUES ($1,$2,$3,$4,$5,$6,$7::jsonb,$8,$9,$10,$11,'discovered',$12)
                            """, paper_id, tenant, user, arxiv_id, revision,
                            c["title"], c["authors"], c["abstract_en"], abstract_id, tr_status,
                            c["published_at"], abstract_hash)

                        await conn.execute("""
                            INSERT INTO exclusions (id, tenant_id, user_id, paper_id, reason)
                            VALUES ($1, $2, $3, $4, 'custom_search_skipped')
                            ON CONFLICT(user_id, paper_id) DO NOTHING
                        """, uuid4(), tenant, user, paper_id)

                        skipped_count += 1

                await conn.execute("""
                    UPDATE custom_search_sessions
                    SET status='completed', updated_at=now(), version=version+1
                    WHERE id=$1
                """, session_id)

        return generated_count, skipped_count, generated_papers
