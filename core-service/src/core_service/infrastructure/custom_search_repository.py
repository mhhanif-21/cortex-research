"""Adapter persistensi sesi, kandidat, dan job pencarian kustom."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4
from persistence.report_admission import ensure_report_capacity, ReportQuotaExceeded

from contracts.digests import sha256_text
from core_service.infrastructure.custom_search_errors import (
    CustomSearchError,
    CustomSearchQuotaError,
    ExpiredSessionError,
    NoResultsError,
    UnknownCandidateError,
)
from core_service.infrastructure.custom_search_decision_support import (
    DEFAULT_SESSION_TTL,
    configured_custom_search_daily_quota as _configured_custom_search_daily_quota,
    load_completed_replay,
    persist_candidate_decision,
    persist_session_finalization,
)
from core_service.infrastructure.paper_decision_persistence import persist_proxy_decision
from core_service.domain.job_queue_enqueue import enqueue_job
from persistence.report_format_selection import resolve_report_format, enqueue_selected_report


class AsyncpgCustomSearchRepository:
    """Tenant- and user-scoped custom search persistence adapter."""

    def __init__(self, pool: Any, session_ttl: timedelta | None = None) -> None:
        """Mengikat pool, session_ttl untuk operasi AsyncpgCustomSearchRepository."""
        self._pool = pool
        self._session_ttl = session_ttl or DEFAULT_SESSION_TTL

    async def filter_excluded_candidates(
        self, tenant_id: str, user_id: str, arxiv_ids: list[str],
    ) -> set[str]:
        """Mengembalikan arxiv_id yang tercatat permanen pada tabel exclusions."""
        if not arxiv_ids:
            return set()
        rows = await self._pool.fetch("""
            SELECT DISTINCT p.arxiv_id FROM exclusions e
            JOIN papers p ON p.id = e.paper_id
            WHERE e.tenant_id = $1 AND e.user_id = $2
              AND p.arxiv_id = ANY($3)
        """, UUID(tenant_id), UUID(user_id), arxiv_ids)
        return {row["arxiv_id"] for row in rows}

    async def filter_history_candidates(
        self, tenant_id: str, user_id: str, arxiv_ids: list[str],
    ) -> set[str]:
        """Mengembalikan arxiv_id yang sudah pernah tampil atau sedang diproses."""
        if not arxiv_ids:
            return set()
        tenant, user = UUID(tenant_id), UUID(user_id)
        async with self._pool.acquire() as conn:
            seen = await conn.fetch("""
                SELECT DISTINCT c.arxiv_id FROM custom_search_candidates c
                JOIN custom_search_sessions s ON s.id=c.session_id
                WHERE c.tenant_id = $1 AND c.user_id = $2
                  AND c.arxiv_id = ANY($3) AND s.purpose='research'
            """, tenant, user, arxiv_ids)
            active = await conn.fetch("""
                SELECT DISTINCT arxiv_id FROM papers
                WHERE tenant_id = $1 AND user_id = $2
                  AND arxiv_id = ANY($3)
                  AND status IN ('accepted', 'processing', 'report_ready')
            """, tenant, user, arxiv_ids)
        return {row["arxiv_id"] for row in seen} | {row["arxiv_id"] for row in active}

    async def filter_candidates(
        self, tenant_id: str, user_id: str, arxiv_ids: list[str],
    ) -> set[str]:
        """Menggabungkan exclusion permanen dan riwayat kandidat/paper aktif."""
        excluded = await self.filter_excluded_candidates(tenant_id, user_id, arxiv_ids)
        history = await self.filter_history_candidates(tenant_id, user_id, arxiv_ids)
        return excluded | history

    async def expire_stale_sessions(self, tenant_id: str, user_id: str) -> int:
        """Menandai sesi aktif yang melewati TTL sebagai kedaluwarsa."""
        result = await self._pool.execute("""
            UPDATE custom_search_sessions
            SET status = 'expired', updated_at = now(), version = version + 1
            WHERE tenant_id = $1 AND user_id = $2 AND status = 'active'
              AND created_at < now() - $3::interval
        """, UUID(tenant_id), UUID(user_id), self._session_ttl)
        return int(result.split()[-1]) if result else 0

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
        studio_room_id: UUID | None = None,
    ) -> None:
        """Persist one active session and its ranked candidate rows in a single transaction."""
        tenant, user = UUID(tenant_id), UUID(user_id)
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute("""
                    INSERT INTO custom_search_sessions (
                        id, tenant_id, user_id, category_key, category_name,
                        max_results, status, purpose, studio_room_id
                    ) VALUES ($1, $2, $3, $4, $5, $6, 'active', $7, $8)
                """, session_id, tenant, user, category_key, category_name, max_results,
                    "studio_example" if studio_room_id else "research", studio_room_id)

                if candidates:
                    # Kandidat ganda antar kategori tidak boleh menggagalkan sesi.
                    await conn.executemany(
                        """
                        INSERT INTO custom_search_candidates (
                            id, session_id, tenant_id, user_id, arxiv_id,
                            source_revision, title, authors, abstract_en,
                            published_at, source_url, search_rank, has_html_source, abstract_id
                        ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8::jsonb, $9, $10, $11, $12, true, $13)
                        ON CONFLICT (session_id, arxiv_id, source_revision) DO NOTHING
                        """,
                        [
                            (
                                c["candidate_id"], session_id, tenant, user, c["arxiv_id"],
                                c["revision"], c["title"], json.dumps(c["authors"]),
                                c["abstract_en"], c["published_at"], c["source_url"], rank, c.get("abstract_id"),
                            )
                            for rank, c in enumerate(candidates, start=1)
                        ],
                    )

    async def _ensure_paper(
        self, conn: Any, tenant: UUID, user: UUID, candidate: dict, status: str,
    ) -> UUID:
        """Mengembalikan paper_id milik pengguna, membuat atau memperbarui secara aman."""
        existing = await conn.fetchrow("""
            SELECT id FROM papers
            WHERE tenant_id=$1 AND user_id=$2 AND arxiv_id=$3 AND source_revision=$4
        """, tenant, user, candidate["arxiv_id"], candidate["source_revision"])
        if existing is not None:
            if status == "processing":
                await conn.execute("""
                    UPDATE papers SET status='processing', updated_at=now(), version=version+1
                    WHERE id=$1 AND tenant_id=$2 AND user_id=$3
                """, existing["id"], tenant, user)
            return existing["id"]

        abstract_hash = sha256_text(candidate["abstract_en"])
        abstract_id = candidate.get("abstract_id")
        translation_status = "azure_translate" if abstract_id else "translation_pending"
        row = await conn.fetchrow("""
            INSERT INTO papers (
                id, tenant_id, user_id, arxiv_id, source_revision,
                title, authors, abstract_en, abstract_id, translation_status,
                published_at, status, abstract_hash
            ) VALUES ($1,$2,$3,$4,$5,$6,$7::jsonb,$8,$9,$10,$11,$12::paper_status,$13)
            ON CONFLICT (tenant_id, arxiv_id, source_revision) DO UPDATE
                SET status=EXCLUDED.status, updated_at=now(), version=papers.version+1
                WHERE papers.user_id = EXCLUDED.user_id
            RETURNING id
        """, uuid4(), tenant, user, candidate["arxiv_id"], candidate["source_revision"],
        candidate["title"], candidate["authors"], candidate["abstract_en"], abstract_id,
        translation_status, candidate["published_at"], status, abstract_hash)
        if row is None:
            raise CustomSearchError("Paper sudah terikat pada pengguna lain dalam tenant ini.")
        return row["id"]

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
        format_id: UUID | None = None, format_revision: int | None = None,
    ) -> tuple[int, int, list[dict]]:
        """Mengantre seluruh kandidat terpilih dan mendebit kuota atomik tanpa publikasi batch parsial."""
        tenant, user = UUID(tenant_id), UUID(user_id)
        generated_count = 0
        skipped_count = 0
        generated_papers: list[dict] = []
        now = datetime.now(timezone.utc)

        async with self._pool.acquire() as conn:
            async with conn.transaction():
                # Kunci per pengguna agar pemeriksaan kuota tidak balapan antar sesi.
                await conn.execute(
                    "SELECT pg_advisory_xact_lock(hashtext($1), hashtext($2))",
                    str(tenant), str(user),
                )
                session = await conn.fetchrow("""
                    SELECT status, finalized_at, created_at < now() - $4::interval AS expired
                    FROM custom_search_sessions
                    WHERE id = $1 AND tenant_id = $2 AND user_id = $3 AND purpose='research'
                    FOR UPDATE
                """, session_id, tenant, user, self._session_ttl)
                if not session:
                    raise CustomSearchError("Sesi pencarian tidak ditemukan.")
                if session["status"] == "completed":
                    replay = await load_completed_replay(
                        conn, tenant, user, session_id, selected_candidate_ids, idempotency_key,
                        requested_pipeline=pipeline_version, requested_format=format_id, requested_revision=format_revision,
                    )
                    if replay is not None:
                        return replay
                    raise CustomSearchError("Sesi pencarian sudah difinalisasi.")
                if session["status"] == "expired" or session["expired"]:
                    await conn.execute("""
                        UPDATE custom_search_sessions
                        SET status='expired', updated_at=now(), version=version+1
                        WHERE id=$1 AND tenant_id=$2 AND user_id=$3 AND status='active'
                    """, session_id, tenant, user)
                    raise ExpiredSessionError("Sesi pencarian sudah kedaluwarsa.")
                if session["status"] != "active":
                    raise CustomSearchError("Sesi pencarian sudah tidak aktif.")

                from persistence.report_admission import lock_report_account
                await lock_report_account(conn, tenant, user)
                selection = await resolve_report_format(
                    conn, tenant, user, pipeline_version, format_id=format_id, revision=format_revision
                )
                pipeline_version = selection.pipeline_version

                candidates = await conn.fetch("""
                    SELECT * FROM custom_search_candidates
                    WHERE session_id = $1
                    ORDER BY search_rank
                """, session_id)

                known_ids = {c["id"] for c in candidates}
                unknown = [str(cid) for cid in selected_candidate_ids if cid not in known_ids]
                if unknown:
                    if not candidates:
                        raise NoResultsError("Sesi pencarian tidak memiliki kandidat.")
                    raise UnknownCandidateError("Kandidat tidak dikenal: " + ", ".join(sorted(unknown)))

                cap = _configured_custom_search_daily_quota()
                try:
                    await ensure_report_capacity(conn, tenant, user, units=len(selected_candidate_ids), limit=cap)
                except ReportQuotaExceeded as exc:
                    raise CustomSearchQuotaError(str(exc)) from exc

                selected_set = set(selected_candidate_ids)

                for c in candidates:
                    candidate_id = c["id"]
                    arxiv_id = c["arxiv_id"]
                    revision = c["source_revision"]

                    if candidate_id in selected_set:
                        paper_id = await self._ensure_paper(conn, tenant, user, c, "processing")
                        await persist_candidate_decision(
                            conn, candidate_id, paper_id, tenant, user, "selected", now,
                        )

                        await persist_proxy_decision(
                            conn,
                            tenant_id=tenant,
                            user_id=user,
                            paper_id=paper_id,
                            action="accept",
                            mutation_id=f"{idempotency_key}_{candidate_id}",
                            label_source="custom_search",
                            proxy_idempotency_key=idempotency_key,
                            correlation_id=correlation_id,
                            created_at=now,
                        )

                        # Job dijadwalkan bertahap 3 menit antar paper agar antrean stabil.
                        job_id = uuid4()
                        job_key = f"report:{pipeline_version}:{paper_id}"
                        ik = f"{idempotency_key}_{paper_id}"
                        next_attempt_at = now + timedelta(minutes=generated_count * 3)
                        persisted_job = await enqueue_selected_report(
                            conn, selection=selection, paper_id=paper_id, tenant_id=tenant, user_id=user,
                            job_type="report_generation_v2", business_key=job_key,
                            idempotency_key=ik, next_attempt_at=next_attempt_at,
                            correlation_id=correlation_id, job_id=job_id, conflict="touch",
                            returning="job_id",
                        )
                        if persisted_job is not None:
                            job_id = UUID(str(persisted_job["job_id"]))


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
                        paper_id = await self._ensure_paper(conn, tenant, user, c, "discovered")
                        await persist_candidate_decision(
                            conn, candidate_id, paper_id, tenant, user, "rejected", now,
                        )

                        await conn.execute("""
                            INSERT INTO exclusions (id, tenant_id, user_id, paper_id, reason)
                            VALUES ($1, $2, $3, $4, 'custom_search_skipped')
                            ON CONFLICT(user_id, paper_id) DO NOTHING
                        """, uuid4(), tenant, user, paper_id)
                        skipped_count += 1

                await conn.execute("""
                    UPDATE custom_search_sessions
                    SET status='completed', finalized_at=$2, finalized_by='user',
                        updated_at=$2, version=version+1
                    WHERE id=$1 AND tenant_id=$3 AND user_id=$4 AND status='active'
                """, session_id, now, tenant, user)
                await persist_session_finalization(
                    conn, tenant, user, session_id, selected_candidate_ids,
                    idempotency_key, correlation_id,
                    format_reference={"pipeline_version": selection.pipeline_version,
                        "format_id": str(selection.format_id) if selection.format_id else None,
                        "format_revision": selection.revision},
                )

        return generated_count, skipped_count, generated_papers
