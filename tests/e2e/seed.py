"""Pembantu penyemaian data untuk harness E2E berbasis PostgreSQL nyata."""

from __future__ import annotations

import json
from datetime import date, datetime, time as clock_time, timezone
from uuid import UUID, uuid4

from contracts.api.v1.model_routes import GEMINI_MODEL_IDS, MODEL_ROUTE_KEYS


def new_scope() -> tuple[UUID, UUID]:
    """Membuat pasangan tenant dan user acak untuk satu skenario."""

    return uuid4(), uuid4()


async def seed_scope(pool, tenant_id: UUID, user_id: UUID, *, role: str = "owner") -> None:
    """Menyisipkan pengguna auth dan keanggotaan aktif untuk autentikasi runtime."""

    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO auth.users (id, email) VALUES ($1, $2) ON CONFLICT (id) DO NOTHING",
            user_id,
            f"{user_id}@e2e.example",
        )
        await conn.execute(
            """INSERT INTO memberships (id, tenant_id, user_id, role, status, joined_at)
               VALUES ($1, $2, $3, $4::membership_role, 'active', now())
               ON CONFLICT (tenant_id, user_id) DO NOTHING""",
            uuid4(),
            tenant_id,
            user_id,
            role,
        )


async def seed_model_routes(pool, tenant_id: UUID, user_id: UUID) -> None:
    """Menyisipkan dua belas route model agar router worker dapat membekukan snapshot."""

    models = json.dumps(list(GEMINI_MODEL_IDS))
    async with pool.acquire() as conn:
        await conn.executemany(
            """INSERT INTO model_routes (id, tenant_id, user_id, route_key, models)
               VALUES ($1, $2, $3, $4, $5::jsonb)
               ON CONFLICT (tenant_id, user_id, route_key) DO NOTHING""",
            [
                (uuid4(), tenant_id, user_id, route_key, models)
                for route_key in MODEL_ROUTE_KEYS
            ],
        )


async def seed_settings(
    pool,
    tenant_id: UUID,
    user_id: UUID,
    *,
    timezone: str = "Asia/Jakarta",
    fetch_time: str = "06:00",
    notification_time: str = "09:00",
    reminder_time: str = "20:00",
    generation_config: dict | None = None,
    personalization_config: dict | None = None,
) -> None:
    """Menyisipkan pengaturan pengguna yang mengendalikan jadwal dan kuota."""

    async with pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO user_settings
               (id, tenant_id, user_id, timezone, fetch_time, notification_time, reminder_time,
                generation_config, personalization_config)
               VALUES ($1, $2, $3, $4, $5::time, $6::time, $7::time, $8::jsonb, $9::jsonb)
               ON CONFLICT (tenant_id, user_id) DO UPDATE SET
                 timezone = EXCLUDED.timezone,
                 fetch_time = EXCLUDED.fetch_time,
                 notification_time = EXCLUDED.notification_time,
                 reminder_time = EXCLUDED.reminder_time,
                 generation_config = EXCLUDED.generation_config,
                 personalization_config = EXCLUDED.personalization_config""",
            uuid4(),
            tenant_id,
            user_id,
            timezone,
            clock_time.fromisoformat(fetch_time),
            clock_time.fromisoformat(notification_time),
            clock_time.fromisoformat(reminder_time),
            json.dumps(generation_config if generation_config is not None else {"min_reports": 1, "max_reports": 4}),
            json.dumps(personalization_config if personalization_config is not None else {}),
        )


async def seed_daily_slots(
    pool,
    tenant_id: UUID,
    user_id: UUID,
    names: tuple[str, ...] = ("Machine Learning", "Natural Language Processing"),
) -> None:
    """Menyisipkan kategori dan topic slot aktif untuk alur daily discovery."""

    async with pool.acquire() as conn:
        for rank, name in enumerate(names, start=1):
            category_id = uuid4()
            await conn.execute(
                "INSERT INTO categories (id, tenant_id, user_id, name) VALUES ($1, $2, $3, $4)",
                category_id,
                tenant_id,
                user_id,
                name,
            )
            await conn.execute(
                """INSERT INTO topic_slots (id, tenant_id, user_id, category_id, rank, is_active)
                   VALUES ($1, $2, $3, $4, $5, true)""",
                uuid4(),
                tenant_id,
                user_id,
                category_id,
                rank,
            )


async def seed_offered_papers(
    pool,
    tenant_id: UUID,
    user_id: UUID,
    local_date: date,
    arxiv_ids: tuple[str, ...] = ("2601.00001", "2601.00002"),
) -> list[tuple[UUID, UUID]]:
    """Menyisipkan daftar harian beserta paper berstatus offered dan itemnya."""

    results: list[tuple[UUID, UUID]] = []
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT id FROM daily_lists WHERE tenant_id=$1 AND user_id=$2 AND local_date=$3",
            tenant_id,
            user_id,
            local_date,
        )
        daily_list_id = row["id"] if row else uuid4()
        if row is None:
            await conn.execute(
                "INSERT INTO daily_lists (id, tenant_id, user_id, local_date, status) VALUES ($1,$2,$3,$4,'active')",
                daily_list_id,
                tenant_id,
                user_id,
                local_date,
            )
        for rank, arxiv_id in enumerate(arxiv_ids, start=1):
            paper_id = uuid4()
            await conn.execute(
                """INSERT INTO papers
                   (id, tenant_id, user_id, arxiv_id, source_revision, title, authors, abstract_en,
                    published_at, status, abstract_hash)
                   VALUES ($1,$2,$3,$4,'v1',$5,'["Cortex Tester"]'::jsonb,$6,now(),'offered',$7)""",
                paper_id,
                tenant_id,
                user_id,
                arxiv_id,
                f"Offered paper {arxiv_id}",
                f"Abstract for {arxiv_id}",
                f"sha256:{arxiv_id}",
            )
            item_id = uuid4()
            await conn.execute(
                """INSERT INTO daily_list_items
                   (id, tenant_id, user_id, daily_list_id, paper_id, rank, offered_at, triage_state)
                   VALUES ($1,$2,$3,$4,$5,$6,now(),'offered')""",
                item_id,
                tenant_id,
                user_id,
                daily_list_id,
                paper_id,
                rank,
            )
            results.append((paper_id, item_id))
    return results


async def seed_papers(
    pool,
    tenant_id: UUID,
    user_id: UUID,
    arxiv_ids: tuple[str, ...] = ("2601.00001",),
    *,
    status: str = "offered",
) -> list[UUID]:
    """Menyisipkan paper berdiri sendiri tanpa daftar harian untuk skenario cold-start."""

    paper_ids: list[UUID] = []
    async with pool.acquire() as conn:
        for arxiv_id in arxiv_ids:
            paper_id = uuid4()
            await conn.execute(
                """INSERT INTO papers
                   (id, tenant_id, user_id, arxiv_id, source_revision, title, authors, abstract_en,
                    published_at, status, abstract_hash)
                   VALUES ($1,$2,$3,$4,'v1',$5,'["Cortex Tester"]'::jsonb,$6,now(),$7::paper_status,$8)""",
                paper_id,
                tenant_id,
                user_id,
                arxiv_id,
                f"Paper {arxiv_id}",
                f"Abstract {arxiv_id}",
                status,
                f"sha256:{arxiv_id}",
            )
            paper_ids.append(paper_id)
    return paper_ids


async def seed_triage_decision(
    pool,
    tenant_id: UUID,
    user_id: UUID,
    paper_id: UUID,
    *,
    action: str = "accept",
    created_at=None,
) -> None:
    """Menyisipkan keputusan triase untuk mensimulasikan aktivitas pengguna."""

    async with pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO triage_decisions
               (id, tenant_id, user_id, paper_id, action, score_source, client_mutation_id, created_at, updated_at)
               VALUES ($1,$2,$3,$4,$5,'manual',$6,$7,$7)""",
            uuid4(),
            tenant_id,
            user_id,
            paper_id,
            action,
            f"seed-{uuid4()}",
            created_at or datetime.now(timezone.utc),
        )


async def enqueue_job(
    pool,
    *,
    tenant_id: UUID,
    user_id: UUID,
    job_type: str,
    business_key: str,
    payload_ref: str,
    priority: int = 0,
    correlation_id: UUID | None = None,
) -> UUID:
    """Menyisipkan satu job terjadwal siap klaim untuk skenario E2E."""

    job_id = uuid4()
    async with pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO job_queue
               (job_id, tenant_id, user_id, job_type, business_key, idempotency_key,
                payload_ref, contract_version, status, priority, next_attempt_at,
                correlation_id, created_at, updated_at, version)
               VALUES ($1, $2, $3, $4, $5, 'v1', $6, 'core.v1', 'queued', $7, now(),
                       $8, now(), now(), 1)""",
            job_id,
            tenant_id,
            user_id,
            job_type,
            business_key,
            payload_ref,
            priority,
            correlation_id or uuid4(),
        )
    return job_id


async def count_rows(pool, table: str, where: str = "TRUE", *args) -> int:
    """Menghitung baris tabel dengan klausa aman dari pemanggil uji."""

    async with pool.acquire() as conn:
        return int(await conn.fetchval(f"SELECT count(*) FROM {table} WHERE {where}", *args))


__all__ = [
    "count_rows",
    "enqueue_job",
    "new_scope",
    "seed_daily_slots",
    "seed_model_routes",
    "seed_offered_papers",
    "seed_papers",
    "seed_scope",
    "seed_settings",
    "seed_triage_decision",
]
