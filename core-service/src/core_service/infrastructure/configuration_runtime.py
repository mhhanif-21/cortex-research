"""Tenant-safe PostgreSQL runtime for settings configuration."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import Any
from uuid import UUID, uuid4


class ConfigurationConflictError(ValueError):
    """Raised when a bounded configuration mutation conflicts."""


def _uuid(value: str | UUID) -> UUID:
    try:
        return UUID(str(value))
    except (TypeError, ValueError) as exc:
        raise ValueError("tenant, user, and category identifiers must be UUIDs") from exc


def _generation_config(value: dict[str, Any] | None, *, strict: bool = True) -> dict[str, int]:
    if isinstance(value, str):
        value = json.loads(value)
    value = value or {"min_reports": 1, "max_reports": 4}
    allowed_keys = {"min_reports", "max_reports"} if strict else {"category", "min_reports", "max_reports"}
    if set(value).difference(allowed_keys):
        raise ValueError("generation config contains unsupported keys")
    minimum, maximum = value.get("min_reports", 1), value.get("max_reports", 4)
    if not isinstance(minimum, int) or not isinstance(maximum, int) or not 1 <= minimum <= maximum <= 4:
        raise ValueError("generation config must satisfy 1 <= min_reports <= max_reports <= 4")
    return {"min_reports": minimum, "max_reports": maximum}


class AsyncpgConfigurationRepository:
    """Persist goals, categories, ranks, pins and date-bounded plans."""

    def __init__(self, pool: Any) -> None:
        self._pool = pool

    async def replace_goal(self, tenant_id: str, user_id: str, text: str, now: datetime | None = None) -> str:
        normalized = text.strip()
        if not normalized:
            raise ValueError("goal text is required")
        now = now or datetime.now(timezone.utc)
        tenant, user = _uuid(tenant_id), _uuid(user_id)
        async with self._pool.acquire() as connection:
            async with connection.transaction():
                old = await connection.fetchrow(
                    "SELECT id, version, goal_text FROM research_goals WHERE tenant_id=$1 AND user_id=$2 AND effective_to IS NULL FOR UPDATE",
                    tenant, user,
                )
                if old and old["goal_text"] == normalized:
                    return str(old["id"])
                if old:
                    await connection.execute("UPDATE research_goals SET effective_to=$1, updated_at=$1 WHERE id=$2", now, old["id"])
                goal_id = uuid4()
                await connection.execute(
                    "INSERT INTO research_goals(id,tenant_id,user_id,goal_text,effective_from,version) VALUES($1,$2,$3,$4,$5,$6)",
                    goal_id, tenant, user, normalized, now, (old["version"] + 1 if old else 1),
                )
                return str(goal_id)

    async def set_category_state(self, tenant_id: str, user_id: str, category_id: str, *, locked: bool | None = None, archived: bool | None = None) -> None:
        if locked is None and archived is None:
            raise ValueError("a category state change is required")
        tenant, user, category = _uuid(tenant_id), _uuid(user_id), _uuid(category_id)
        assignments: list[str] = []
        arguments: list[Any] = []
        if locked is not None:
            arguments.append(locked)
            assignments.append(f"is_locked=${len(arguments)}")
        if archived is not None:
            assignments.append("archived_at=now()" if archived else "archived_at=NULL")
        arguments.extend([tenant, user, category])
        result = await self._pool.execute(
            f"UPDATE categories SET {', '.join(assignments)}, updated_at=now() WHERE tenant_id=${len(arguments)-2} AND user_id=${len(arguments)-1} AND id=${len(arguments)}",
            *arguments,
        )
        if result == "UPDATE 0":
            raise LookupError("category is unavailable")

    async def replace_topics(self, tenant_id: str, user_id: str, category_ids: list[str]) -> None:
        if not 1 <= len(category_ids) <= 30 or len(set(category_ids)) != len(category_ids):
            raise ValueError("topics must contain 1..30 unique categories")
        tenant, user = _uuid(tenant_id), _uuid(user_id)
        categories = [_uuid(category_id) for category_id in category_ids]
        async with self._pool.acquire() as connection:
            async with connection.transaction():
                valid = await connection.fetchval(
                    "SELECT count(*) FROM categories WHERE tenant_id=$1 AND user_id=$2 AND archived_at IS NULL AND id=ANY($3::uuid[])",
                    tenant, user, categories,
                )
                if valid != len(categories):
                    raise ValueError("topic category is unavailable")
                await connection.execute("DELETE FROM topic_slots WHERE tenant_id=$1 AND user_id=$2", tenant, user)
                await connection.executemany(
                    "INSERT INTO topic_slots(id,tenant_id,user_id,category_id,rank,is_active,temporary_pin) VALUES($1,$2,$3,$4,$5,$6,false)",
                    [(uuid4(), tenant, user, category, rank, rank <= 10) for rank, category in enumerate(categories, 1)],
                )

    async def pin(self, tenant_id: str, user_id: str, category_id: str) -> None:
        """Activate one rank 11+ category and displace the base rank-ten slot."""
        tenant, user, category = _uuid(tenant_id), _uuid(user_id), _uuid(category_id)
        async with self._pool.acquire() as connection:
            async with connection.transaction():
                slot = await connection.fetchrow(
                    "SELECT id, rank FROM topic_slots WHERE tenant_id=$1 AND user_id=$2 AND category_id=$3 FOR UPDATE", tenant, user, category,
                )
                if slot is None or slot["rank"] <= 10:
                    raise ValueError("only rank 11+ can be pinned")
                await connection.execute(
                    "UPDATE topic_slots SET is_active=(rank <= 9), temporary_pin=false WHERE tenant_id=$1 AND user_id=$2", tenant, user,
                )
                await connection.execute("UPDATE topic_slots SET is_active=true, temporary_pin=true WHERE id=$1", slot["id"])

    async def create_plan(self, tenant_id: str, user_id: str, start: date, end: date, category_ids: list[str], generation_config: dict[str, Any] | None = None) -> str:
        if start > end:
            raise ValueError("plan start date must not be after end date")
        if not 1 <= len(category_ids) <= 30 or len(set(category_ids)) != len(category_ids):
            raise ValueError("plan topics must contain 1..30 unique categories")
        tenant, user = _uuid(tenant_id), _uuid(user_id)
        categories, config = [_uuid(category_id) for category_id in category_ids], _generation_config(generation_config)
        async with self._pool.acquire() as connection:
            async with connection.transaction():
                await connection.execute(
                    "SELECT pg_advisory_xact_lock(hashtext($1 || ':' || $2))",
                    str(tenant),
                    str(user),
                )
                valid = await connection.fetchval(
                    "SELECT count(*) FROM categories WHERE tenant_id=$1 AND user_id=$2 AND archived_at IS NULL AND id=ANY($3::uuid[])",
                    tenant, user, categories,
                )
                if valid != len(categories):
                    raise ValueError("plan category is unavailable")
                if await connection.fetchval("SELECT count(*) FROM topic_plans WHERE tenant_id=$1 AND user_id=$2", tenant, user) >= 7:
                    raise ConfigurationConflictError("maximum 7 plans")
                overlap = await connection.fetchval(
                    "SELECT EXISTS(SELECT 1 FROM topic_plans WHERE tenant_id=$1 AND user_id=$2 AND start_date <= $4 AND end_date >= $3)",
                    tenant, user, start, end,
                )
                if overlap:
                    raise ConfigurationConflictError("plan dates overlap")
                plan_id = uuid4()
                await connection.execute(
                    "INSERT INTO topic_plans(id,tenant_id,user_id,start_date,end_date,status,generation_config) VALUES($1,$2,$3,$4,$5,'scheduled',$6::jsonb)",
                    plan_id, tenant, user, start, end, json.dumps(config),
                )
                await connection.executemany(
                    "INSERT INTO topic_plan_items(id,tenant_id,user_id,plan_id,category_id,rank) VALUES($1,$2,$3,$4,$5,$6)",
                    [(uuid4(), tenant, user, plan_id, category, rank) for rank, category in enumerate(categories, 1)],
                )
                return str(plan_id)

    async def effective_topics(self, tenant_id: str, user_id: str, local_date: date) -> dict[str, Any]:
        """Resolve a date-effective plan without changing the saved base ranks."""
        tenant, user = _uuid(tenant_id), _uuid(user_id)
        plan = await self._pool.fetchrow(
            "SELECT id, generation_config FROM topic_plans WHERE tenant_id=$1 AND user_id=$2 AND start_date <= $3 AND end_date >= $3 ORDER BY start_date DESC LIMIT 1",
            tenant, user, local_date,
        )
        if plan:
            rows = await self._pool.fetch(
                "SELECT category_id FROM topic_plan_items WHERE tenant_id=$1 AND user_id=$2 AND plan_id=$3 ORDER BY rank", tenant, user, plan["id"],
            )
            return {"source": "plan", "plan_id": str(plan["id"]), "categories": [str(row["category_id"]) for row in rows], "generation_config": _generation_config(plan["generation_config"])}
        rows = await self._pool.fetch(
            "SELECT category_id FROM topic_slots WHERE tenant_id=$1 AND user_id=$2 AND is_active=true ORDER BY rank", tenant, user,
        )
        settings = await self._pool.fetchval(
            "SELECT generation_config FROM user_settings WHERE tenant_id=$1 AND user_id=$2", tenant, user,
        )
        return {"source": "default", "plan_id": None, "categories": [str(row["category_id"]) for row in rows], "generation_config": _generation_config(settings, strict=False)}


_configuration_repo: AsyncpgConfigurationRepository | None = None


def set_configuration_repo(repo: AsyncpgConfigurationRepository | None) -> None:
    global _configuration_repo
    _configuration_repo = repo


def get_configuration_repo() -> AsyncpgConfigurationRepository:
    if _configuration_repo is None:
        raise RuntimeError("ConfigurationRepository not configured")
    return _configuration_repo
