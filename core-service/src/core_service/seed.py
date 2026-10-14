"""Seeder idempoten yang memulihkan diri untuk pengembangan lokal dan penyediaan database."""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import time
from uuid import UUID, uuid4

import asyncpg
from core_service.infrastructure.database_settings import CORE_PRIVILEGED_DATABASE_SERVER_SETTINGS

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
LOGGER = logging.getLogger(__name__)

DEFAULT_CATEGORIES = [
    "Agentic AI",
    "Machine Learning",
    "Natural Language Processing",
    "Computer Vision",
    "RAG",
    "Graph-RAG",
    "Knowledge Graphs",
    "Explainable AI",
    "Federated Learning",
    "AI Evaluation",
]

DEFAULT_GOAL = "Memantau perkembangan Artificial Intelligence, Machine Learning, dan implementasinya."
DEFAULT_TIMEZONE = "Asia/Jakarta"
DEFAULT_FETCH_TIME = time(8, 0)
DEFAULT_REMINDER_TIME = time(20, 0)


def load_env_database_url() -> str:
    """Memuat URL database dari environment atau berkas .env."""
    url = os.getenv("DATABASE_URL", "").strip()
    if url:
        return url
    env_paths = [".env", "core-service/.env", "../.env"]
    for path in env_paths:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and line.startswith("DATABASE_URL="):
                        return line.split("=", 1)[1].strip("\"'")
    raise RuntimeError("DATABASE_URL is not configured")


async def seed_database(database_url: str) -> None:
    """Mengisi database dengan data seed awal yang idempoten."""
    LOGGER.info("Connecting to database...")
    pool = await asyncpg.create_pool(
        database_url,
        min_size=1,
        max_size=2,
        server_settings=CORE_PRIVILEGED_DATABASE_SERVER_SETTINGS,
    )
    try:
        async with pool.acquire() as conn:
            # 1. Discover all known users from auth.users or memberships or user_settings
            auth_users = await conn.fetch("SELECT id FROM auth.users")
            user_ids: list[UUID] = []
            if auth_users:
                user_ids = [UUID(str(row["id"])) for row in auth_users]
            else:
                existing_m = await conn.fetch("SELECT DISTINCT user_id FROM memberships")
                user_ids = [UUID(str(row["user_id"])) for row in existing_m]

            if not user_ids:
                LOGGER.warning("No users found in auth.users or memberships. Creating default local dev user...")
                dev_user_id = uuid4()
                user_ids = [dev_user_id]

            LOGGER.info("Found %d user(s) to inspect/seed.", len(user_ids))

            for user_id in user_ids:
                async with conn.transaction():
                    # 2. Ensure tenant & active membership
                    membership = await conn.fetchrow(
                        "SELECT tenant_id FROM memberships WHERE user_id = $1 AND status = 'active' LIMIT 1",
                        user_id,
                    )
                    if membership is not None:
                        tenant_id = UUID(str(membership["tenant_id"]))
                    else:
                        tenant_id = uuid4()
                        await conn.execute(
                            """
                            INSERT INTO memberships (id, tenant_id, user_id, role, status, joined_at, created_at, updated_at, version)
                            VALUES ($1, $2, $3, 'owner', 'active', now(), now(), now(), 1)
                            ON CONFLICT (tenant_id, user_id) DO UPDATE SET status='active'
                            """,
                            uuid4(), tenant_id, user_id,
                        )
                        LOGGER.info("Created active membership for user %s with tenant %s", user_id, tenant_id)

                    # 3. Ensure user_settings
                    settings = await conn.fetchrow(
                        "SELECT id FROM user_settings WHERE tenant_id = $1 AND user_id = $2",
                        tenant_id, user_id,
                    )
                    if settings is None:
                        await conn.execute(
                            """
                            INSERT INTO user_settings (
                                id, tenant_id, user_id, timezone, fetch_time, notification_time, reminder_time,
                                generation_config, personalization_config, created_at, updated_at, version
                            ) VALUES (
                                $1, $2, $3, $4, $5, $6, $7,
                                '{"min_reports": 1, "max_reports": 4}'::jsonb,
                                '{"training_help": true, "reader_theme": "dark"}'::jsonb,
                                now(), now(), 1
                            )
                            """,
                            uuid4(), tenant_id, user_id, DEFAULT_TIMEZONE, DEFAULT_FETCH_TIME,
                            time(9, 0), DEFAULT_REMINDER_TIME,
                        )
                        LOGGER.info("Seeded default user_settings for user %s", user_id)

                    # 4. Ensure research_goals
                    goal = await conn.fetchval(
                        "SELECT goal_text FROM research_goals WHERE tenant_id = $1 AND user_id = $2 AND effective_to IS NULL LIMIT 1",
                        tenant_id, user_id,
                    )
                    if not goal:
                        await conn.execute(
                            """
                            INSERT INTO research_goals (id, tenant_id, user_id, goal_text, effective_from, created_at, updated_at, version)
                            VALUES ($1, $2, $3, $4, now(), now(), now(), 1)
                            """,
                            uuid4(), tenant_id, user_id, DEFAULT_GOAL,
                        )
                        LOGGER.info("Seeded default research_goal for user %s", user_id)

                    # 5. Ensure 10 standard categories and topic_slots if user has none
                    existing_slots = await conn.fetch(
                        "SELECT id FROM topic_slots WHERE user_id = $1 AND is_active = true",
                        user_id,
                    )
                    if not existing_slots:
                        for rank, cat_name in enumerate(DEFAULT_CATEGORIES, start=1):
                            row = await conn.fetchrow(
                                """
                                SELECT id FROM categories
                                WHERE tenant_id = $1 AND user_id = $2 AND lower(name) = lower($3) AND archived_at IS NULL
                                LIMIT 1
                                """,
                                tenant_id, user_id, cat_name,
                            )
                            if row is None:
                                cat_id = uuid4()
                                await conn.execute(
                                    """
                                    INSERT INTO categories (id, tenant_id, user_id, name, created_at, updated_at, version)
                                    VALUES ($1, $2, $3, $4, now(), now(), 1)
                                    """,
                                    cat_id, tenant_id, user_id, cat_name,
                                )
                                actual_cat_id = cat_id
                            else:
                                actual_cat_id = UUID(str(row["id"]))

                            await conn.execute(
                                """
                                INSERT INTO topic_slots (id, tenant_id, user_id, category_id, rank, is_active, created_at, updated_at, version)
                                VALUES ($1, $2, $3, $4, $5, true, now(), now(), 1)
                                """,
                                uuid4(), tenant_id, user_id, actual_cat_id, rank,
                            )
                        LOGGER.info("Seeded %d categories & topic slots for user %s", len(DEFAULT_CATEGORIES), user_id)
                    else:
                        LOGGER.info("User %s already has %d active topic slot(s). Skipping slot creation.", user_id, len(existing_slots))

                    # 6. Ensure upcoming daily jobs in job_queue
                    from core_service.infrastructure.daily_schedule_coordinator import sync_user_schedules
                    job_ids = await sync_user_schedules(conn, tenant_id, user_id)
                    LOGGER.info("Seeded %d scheduled jobs in job_queue for user %s", len(job_ids), user_id)

        LOGGER.info("Database seeding completed successfully.")
    finally:
        await pool.close()


def main() -> None:
    """Menjalankan seed database menggunakan URL yang tersedia."""
    db_url = load_env_database_url()
    asyncio.run(seed_database(db_url))


if __name__ == "__main__":
    main()
