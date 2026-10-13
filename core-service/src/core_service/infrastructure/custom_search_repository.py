"""Adapter persistensi sesi, kandidat, dan job pencarian kustom."""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

from contracts.digests import sha256_text
from core_service.infrastructure.custom_search_errors import (
    CustomSearchError,
    CustomSearchQuotaError,
    ExpiredSessionError,
    NoResultsError,
    UnknownCandidateError,
)
from core_service.domain.job_queue_enqueue import enqueue_job
from core_service.domain.report_format_settings import resolve_pipeline_version


DEFAULT_SESSION_TTL = timedelta(hours=24)
CUSTOM_SEARCH_QUOTA_CAPABILITY = "custom-search-report-generation"
DEFAULT_DAILY_QUOTA = 50


def _configured_custom_search_daily_quota() -> int:
    """Membaca batas laporan kustom harian dengan nilai default 50."""

    raw = os.getenv("CUSTOM_SEARCH_REPORT_DAILY_QUOTA", "").strip()
    if not raw:
        return DEFAULT_DAILY_QUOTA
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError("CUSTOM_SEARCH_REPORT_DAILY_QUOTA must be an integer from 1 to 100") from exc
    if not 1 <= value <= 100:
        raise ValueError("CUSTOM_SEARCH_REPORT_DAILY_QUOTA must be an integer from 1 to 100")
    return value


class AsyncpgCustomSearchRepository:
    """Tenant- and user-scoped custom search persistence adapter."""

    def __init__(self, pool: Any, session_ttl: timedelta | None = None) -> None:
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
                SELECT DISTINCT arxiv_id FROM custom_search_candidates
                WHERE tenant_id = $1 AND user_id = $2
                  AND arxiv_id = ANY($3)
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
    ) -> tuple[int, int, list[dict]]:
        """Generate report jobs for selected candidates and debit the quota ledger.

        Permintaan ditolak lebih dulu bila kuota harian tidak cukup untuk seluruh
        kandidat terpilih sehingga tidak ada job atau debit yang ditulis sebagian.
        """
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
                    SELECT status, created_at < now() - $4::interval AS expired
                    FROM custom_search_sessions
                    WHERE id = $1 AND tenant_id = $2 AND user_id = $3
                    FOR UPDATE
                """, session_id, tenant, user, self._session_ttl)
                if not session:
                    raise CustomSearchError("Sesi pencarian tidak ditemukan.")
                if session["status"] == "expired" or session["expired"]:
                    await conn.execute("""
                        UPDATE custom_search_sessions
                        SET status='expired', updated_at=now(), version=version+1
                        WHERE id=$1 AND tenant_id=$2 AND user_id=$3 AND status='active'
                    """, session_id, tenant, user)
                    raise ExpiredSessionError("Sesi pencarian sudah kedaluwarsa.")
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

                known_ids = {c["id"] for c in candidates}
                unknown = [str(cid) for cid in selected_candidate_ids if cid not in known_ids]
                if unknown:
                    if not candidates:
                        raise NoResultsError("Sesi pencarian tidak memiliki kandidat.")
                    raise UnknownCandidateError("Kandidat tidak dikenal: " + ", ".join(sorted(unknown)))

                cap = _configured_custom_search_daily_quota()
                used = await conn.fetchval("""
                    SELECT COALESCE(sum(units),0) FROM quota_usage_log
                    WHERE tenant_id=$1 AND user_id=$2 AND capability=$3
                      AND period_start=CURRENT_DATE
                """, tenant, user, CUSTOM_SEARCH_QUOTA_CAPABILITY)
                if int(used or 0) + len(selected_candidate_ids) > cap:
                    raise CustomSearchQuotaError(
                        f"Kuota generate custom search harian habis: {int(used or 0)} dari {cap} unit terpakai."
                    )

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
                        paper_id = await self._ensure_paper(conn, tenant, user, c, "processing")

                        decision_id = uuid4()
                        inserted = await conn.execute("""
                            INSERT INTO triage_decisions (
                                id, tenant_id, user_id, paper_id, action,
                                interest_score, score_source, client_mutation_id
                            ) VALUES ($1,$2,$3,$4,'accept',NULL,'llm_proxy',$5)
                            ON CONFLICT(user_id, client_mutation_id) DO NOTHING
                        """, decision_id, tenant, user, paper_id, f"{idempotency_key}_{candidate_id}")
                        if inserted.endswith("1"):
                            await conn.execute("""
                                INSERT INTO training_examples (
                                    id, tenant_id, user_id, paper_revision_id, interest_score,
                                    label_source, label_definition_version, created_at, updated_at
                                ) VALUES ($1,$2,$3,$4,NULL,'custom_search','f134-t05',$5,$5)
                            """, uuid4(), tenant, user, str(paper_id), now)
                            await enqueue_job(
                                conn, tenant_id=tenant, user_id=user,
                                job_type="triage.proxy_interest_score",
                                business_key=f"triage-score:{decision_id}",
                                idempotency_key=idempotency_key,
                                payload_ref=json.dumps({"decision_id": str(decision_id), "score_range": [7, 10]}),
                                contract_version="1.0", correlation_id=correlation_id,
                                conflict="nothing",
                            )

                        # Job dijadwalkan bertahap 3 menit antar paper agar antrean stabil.
                        job_id = uuid4()
                        job_key = f"report:{pipeline_version}:{paper_id}"
                        ik = f"{idempotency_key}_{paper_id}"
                        next_attempt_at = now + timedelta(minutes=generated_count * 3)
                        await enqueue_job(
                            conn, tenant_id=tenant, user_id=user,
                            job_type="report_generation_v2", business_key=job_key,
                            idempotency_key=ik, next_attempt_at=next_attempt_at,
                            correlation_id=correlation_id, job_id=job_id, conflict="touch",
                        )

                        await conn.execute("""
                            INSERT INTO quota_usage_log (
                                id, tenant_id, user_id, capability, provider,
                                period_start, units, correlation_id
                            ) VALUES ($1,$2,$3,$4,'gemini',CURRENT_DATE,1,$5)
                        """, uuid4(), tenant, user, CUSTOM_SEARCH_QUOTA_CAPABILITY, correlation_id)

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
                        paper_id = await self._ensure_paper(conn, tenant, user, c, "discovered")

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
