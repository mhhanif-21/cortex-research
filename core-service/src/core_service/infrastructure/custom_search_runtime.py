"""Production custom search runtime — on-demand arXiv discovery by category."""
from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

from contracts.api.v1.f134 import (
    CustomSearchCandidate,
    CustomSearchGenerateResponse,
    CustomSearchResponse,
)
from .manual_arxiv_runtime import ArxivLiveMetadataAdapter


ALLOWED_CATEGORIES = {
    "ai": ("Artificial Intelligence", "cs.AI"),
    "machine-learning": ("Machine Learning", "cs.LG"),
    "nlp": ("Natural Language Processing", "cs.CL"),
    "computer-vision": ("Computer Vision", "cs.CV"),
    "information-retrieval": ("Information Retrieval", "cs.IR"),
    "statistical-ml": ("Statistical Machine Learning", "stat.ML"),
}


class CustomSearchError(ValueError): pass
class InvalidCategoryError(CustomSearchError): pass
class NoResultsError(CustomSearchError): pass


class AsyncpgCustomSearchRepository:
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
            # 1. Papers where user explicitly interacted (status beyond 'offered'/'discovered')
            papers_rows = await conn.fetch("""
                SELECT arxiv_id FROM papers
                WHERE tenant_id = $1 AND user_id = $2
                  AND arxiv_id = ANY($3)
                  AND status NOT IN ('offered', 'discovered')
            """, tenant, user, arxiv_ids)

            # 2. Papers already shown in past custom search sessions
            custom_rows = await conn.fetch("""
                SELECT DISTINCT arxiv_id FROM custom_search_candidates
                WHERE tenant_id = $1 AND user_id = $2
                  AND arxiv_id = ANY($3)
            """, tenant, user, arxiv_ids)

            # 3. Papers explicitly excluded (rejected) — exclusions uses paper_id FK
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
                            published_at, source_url, search_rank, has_html_source
                        ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8::jsonb, $9, $10, $11, $12, true)
                    """, c["candidate_id"], session_id, tenant, user,
                    c["arxiv_id"], c["revision"], c["title"],
                    json.dumps(c["authors"]), c["abstract_en"],
                    c["published_at"], c["source_url"], rank)

    async def generate_reports(
        self,
        *,
        tenant_id: str,
        user_id: str,
        session_id: UUID,
        selected_candidate_ids: list[UUID],
        correlation_id: UUID,
        idempotency_key: str,
    ) -> tuple[int, int, list[dict]]:
        tenant, user = UUID(tenant_id), UUID(user_id)
        generated_count = 0
        skipped_count = 0
        generated_papers: list[dict] = []

        async with self._pool.acquire() as conn:
            async with conn.transaction():
                # Lock session
                session = await conn.fetchrow("""
                    SELECT status FROM custom_search_sessions
                    WHERE id = $1 AND tenant_id = $2 AND user_id = $3
                    FOR UPDATE
                """, session_id, tenant, user)
                if not session:
                    raise CustomSearchError("Sesi pencarian tidak ditemukan.")
                if session["status"] != "active":
                    raise CustomSearchError("Sesi pencarian sudah tidak aktif.")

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
                        # Mark selected
                        await conn.execute(
                            "UPDATE custom_search_candidates SET user_action='selected' WHERE id=$1",
                            candidate_id,
                        )

                        # Upsert paper
                        existing = await conn.fetchrow("""
                            SELECT id FROM papers
                            WHERE tenant_id=$1 AND user_id=$2 AND arxiv_id=$3 AND source_revision=$4
                        """, tenant, user, arxiv_id, revision)
                        paper_id = existing["id"] if existing else uuid4()

                        if not existing:
                            abstract_hash = "sha256:" + hashlib.sha256(c["abstract_en"].encode()).hexdigest()
                            await conn.execute("""
                                INSERT INTO papers (
                                    id, tenant_id, user_id, arxiv_id, source_revision,
                                    title, authors, abstract_en, translation_status,
                                    published_at, status, abstract_hash
                                ) VALUES ($1,$2,$3,$4,$5,$6,$7::jsonb,$8,'translation_pending',$9,'processing',$10)
                            """, paper_id, tenant, user, arxiv_id, revision,
                            c["title"], c["authors"], c["abstract_en"],
                            c["published_at"], abstract_hash)
                        else:
                            await conn.execute("""
                                UPDATE papers SET status='processing', updated_at=now(), version=version+1
                                WHERE id=$1 AND tenant_id=$2 AND user_id=$3
                            """, paper_id, tenant, user)

                        # Add triage decision
                        await conn.execute("""
                            INSERT INTO triage_decisions (
                                id, tenant_id, user_id, paper_id, action,
                                interest_score, score_source, client_mutation_id
                            ) VALUES ($1,$2,$3,$4,'accept',8,'custom_search',$5)
                            ON CONFLICT(user_id, client_mutation_id) DO NOTHING
                        """, uuid4(), tenant, user, paper_id, f"{idempotency_key}_{candidate_id}")

                        # Enqueue report generation job with staggered delay (3 minutes for subsequent papers)
                        job_id = uuid4()
                        job_key = f"report:html_single_paper_v2:{paper_id}"
                        ik = f"{idempotency_key}_{paper_id}"
                        delay_minutes = generated_count * 3
                        next_attempt_at = now + timedelta(minutes=delay_minutes)
                        await conn.execute("""
                            INSERT INTO job_queue (
                                job_id, tenant_id, user_id, job_type, business_key,
                                idempotency_key, contract_version, status, correlation_id,
                                next_attempt_at
                            ) VALUES ($1,$2,$3,'report_generation_v2',$4,$5,'f134.v1','queued',$6,$7)
                            ON CONFLICT(user_id, job_type, business_key, idempotency_key)
                            DO UPDATE SET updated_at=job_queue.updated_at
                        """, job_id, tenant, user, job_key, ik, correlation_id, next_attempt_at)

                        # Audit log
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
                        # Mark skipped
                        await conn.execute(
                            "UPDATE custom_search_candidates SET user_action='skipped' WHERE id=$1",
                            candidate_id,
                        )

                        # Insert paper first (needed for exclusion FK), then exclude
                        existing = await conn.fetchrow("""
                            SELECT id FROM papers
                            WHERE tenant_id=$1 AND user_id=$2 AND arxiv_id=$3 AND source_revision=$4
                        """, tenant, user, arxiv_id, revision)
                        if existing:
                            paper_id = existing["id"]
                        else:
                            paper_id = uuid4()
                            abstract_hash = "sha256:" + hashlib.sha256(c["abstract_en"].encode()).hexdigest()
                            await conn.execute("""
                                INSERT INTO papers (
                                    id, tenant_id, user_id, arxiv_id, source_revision,
                                    title, authors, abstract_en, translation_status,
                                    published_at, status, abstract_hash
                                ) VALUES ($1,$2,$3,$4,$5,$6,$7::jsonb,$8,'translation_pending',$9,'discovered',$10)
                            """, paper_id, tenant, user, arxiv_id, revision,
                            c["title"], c["authors"], c["abstract_en"],
                            c["published_at"], abstract_hash)

                        await conn.execute("""
                            INSERT INTO exclusions (id, tenant_id, user_id, paper_id, reason)
                            VALUES ($1, $2, $3, $4, 'custom_search_skipped')
                            ON CONFLICT(user_id, paper_id) DO NOTHING
                        """, uuid4(), tenant, user, paper_id)

                        skipped_count += 1

                # Mark session completed
                await conn.execute("""
                    UPDATE custom_search_sessions
                    SET status='completed', updated_at=now(), version=version+1
                    WHERE id=$1
                """, session_id)

        return generated_count, skipped_count, generated_papers


class CustomSearchService:
    def __init__(self, repository: AsyncpgCustomSearchRepository, adapter: ArxivLiveMetadataAdapter) -> None:
        self._repository = repository
        self._adapter = adapter

    async def search(
        self, *, tenant_id: str, user_id: str, category_key: str, max_results: int,
    ) -> CustomSearchResponse:
        if category_key not in ALLOWED_CATEGORIES:
            raise InvalidCategoryError(f"Kategori '{category_key}' tidak dikenali.")

        category_name, arxiv_cat = ALLOWED_CATEGORIES[category_key]

        # Search ArXiv — request 3x to account for filtering
        metadata_list = await self._adapter.search_by_category(arxiv_cat, max_results=30)

        # Filter exclusions
        arxiv_ids = [m.identifier for m in metadata_list]
        excluded_ids = await self._repository.filter_candidates(tenant_id, user_id, arxiv_ids)

        total_found = len(metadata_list)
        total_excluded = 0
        total_no_html = 0

        # Separate excluded from valid
        valid_metadata = []
        for m in metadata_list:
            if m.identifier in excluded_ids:
                total_excluded += 1
                continue
            valid_metadata.append(m)

        # Check HTML availability in parallel with bounded concurrency
        if valid_metadata and hasattr(self._adapter, "check_html_availability"):
            sem = asyncio.Semaphore(10)

            async def _check_candidate(m: Any) -> tuple[bool, str | None]:
                async with sem:
                    return await self._adapter.check_html_availability(m.identifier, m.revision)

            check_tasks = [_check_candidate(m) for m in valid_metadata]
            html_results = await asyncio.gather(*check_tasks, return_exceptions=True)
        else:
            html_results = [(True, "native_arxiv_html")] * len(valid_metadata)

        # Build candidates — only those with HTML
        candidate_dicts: list[dict] = []
        for m, res in zip(valid_metadata, html_results):
            has_html = isinstance(res, tuple) and res[0]
            if not has_html:
                total_no_html += 1
                continue
            if len(candidate_dicts) >= max_results:
                break
            candidate_dicts.append({
                "candidate_id": uuid4(),
                "arxiv_id": m.identifier,
                "revision": m.revision,
                "title": m.title,
                "authors": m.authors,
                "abstract_en": m.abstract_en,
                "published_at": m.published_at,
                "source_url": f"https://arxiv.org/abs/{m.identifier}{m.revision}",
            })

        # Store session + candidates even if empty (for tracking)
        session_id = uuid4()
        if candidate_dicts:
            await self._repository.save_session_and_candidates(
                tenant_id=tenant_id, user_id=user_id,
                session_id=session_id, category_key=category_key,
                category_name=category_name, max_results=max_results,
                candidates=candidate_dicts,
            )

        # Build response
        contract_candidates = [
            CustomSearchCandidate(
                candidate_id=c["candidate_id"],
                arxiv_id=c["arxiv_id"],
                revision=c["revision"],
                title=c["title"],
                authors=c["authors"],
                abstract_en=c["abstract_en"],
                published_at=c["published_at"],
                source_url=c["source_url"],
                search_rank=rank,
            )
            for rank, c in enumerate(candidate_dicts, start=1)
        ]

        return CustomSearchResponse(
            session_id=session_id,
            category_key=category_key,
            category_name=category_name,
            candidates=contract_candidates,
            total_found=total_found,
            total_excluded=total_excluded,
            total_no_html=total_no_html,
        )

    async def generate(
        self,
        *,
        tenant_id: str,
        user_id: str,
        session_id: UUID,
        selected_candidate_ids: list[UUID],
        correlation_id: UUID,
        idempotency_key: str,
    ) -> CustomSearchGenerateResponse:
        gen, skip, papers = await self._repository.generate_reports(
            tenant_id=tenant_id, user_id=user_id,
            session_id=session_id, selected_candidate_ids=selected_candidate_ids,
            correlation_id=correlation_id, idempotency_key=idempotency_key,
        )
        return CustomSearchGenerateResponse(
            generated_count=gen,
            skipped_count=skip,
            generated_papers=papers,
        )
