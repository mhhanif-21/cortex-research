"""Asyncpg transaction boundary for durable T05 triage, labels, exclusions, and audit."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from typing import Callable
from uuid import UUID, uuid4

import asyncpg

from contracts.api.v1.papers import TriageRequest, TriageResult
from core_service.infrastructure.report_format_settings import resolve_pipeline_version


class TriageNotFoundError(ValueError):
    """Raised for a paper outside the active tenant/user scope."""


class TriageConflictError(ValueError):
    """Raised when another successful triage has already finalized the paper."""


class TriageUndoError(ValueError):
    """Raised for an invalid, cross-user, or expired undo token."""


class AsyncpgTriageRepository:
    """Apply and undo one paper decision atomically; every decision remains append-only."""

    def __init__(
        self, pool: asyncpg.Pool, undo_secret: str, now: Callable[[], datetime] | None = None
    ) -> None:
        self._pool = pool
        self._secret = undo_secret.encode("utf-8")
        self._now = now or (lambda: datetime.now(timezone.utc))

    @staticmethod
    def _uuid(value: str) -> UUID:
        try:
            return UUID(str(value))
        except (TypeError, ValueError) as exc:
            raise ValueError("triage scope identifiers must be UUIDs") from exc

    def _token(self, decision_id: UUID, paper_id: UUID, user_id: UUID, expires_at: datetime) -> str:
        payload = {"decision_id": str(decision_id), "paper_id": str(paper_id), "user_id": str(user_id), "exp": expires_at.isoformat()}
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        signature = hmac.new(self._secret, encoded, hashlib.sha256).hexdigest()
        return base64.urlsafe_b64encode(encoded + b"." + signature.encode("ascii")).decode("ascii").rstrip("=")

    def _verify_token(self, token: str, paper_id: UUID, user_id: UUID) -> UUID:
        try:
            raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
            encoded, signature = raw.rsplit(b".", 1)
            expected = hmac.new(self._secret, encoded, hashlib.sha256).hexdigest().encode("ascii")
            payload = json.loads(encoded.decode("utf-8"))
            if not hmac.compare_digest(signature, expected):
                raise ValueError
            if UUID(payload["paper_id"]) != paper_id or UUID(payload["user_id"]) != user_id:
                raise ValueError
            if self._now() > datetime.fromisoformat(payload["exp"]):
                raise TriageUndoError("undo window has expired")
            return UUID(payload["decision_id"])
        except TriageUndoError:
            raise
        except (ValueError, KeyError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise TriageUndoError("invalid undo token") from exc

    @staticmethod
    def _score(request: TriageRequest, training_help: bool) -> tuple[int | None, str]:
        if training_help:
            if request.interest_score is None:
                raise ValueError("interest_score is required when training_help is enabled")
            return request.interest_score, "manual"
        if request.interest_score is not None:
            raise ValueError("interest_score must be omitted when proxy scoring is enabled")
        return None, "proxy_pending"

    async def apply(
        self, *, tenant_id: str, user_id: str, paper_id: str, request: TriageRequest,
        idempotency_key: str, correlation_id: UUID,
    ) -> TriageResult:
        tenant, user, paper = self._uuid(tenant_id), self._uuid(user_id), self._uuid(paper_id)
        now = self._now()
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                current = await conn.fetchrow(
                    "SELECT id, status, version FROM papers WHERE id=$1 AND tenant_id=$2 AND user_id=$3 FOR UPDATE",
                    paper, tenant, user,
                )
                if current is None:
                    raise TriageNotFoundError("paper not found")
                previous = await conn.fetchrow(
                    "SELECT action, interest_score, score_source, version FROM triage_decisions WHERE user_id=$1 AND client_mutation_id=$2",
                    user, idempotency_key,
                )
                if previous is not None:
                    return TriageResult(paper_id=paper_id, action=str(previous["action"]), interest_score=previous["interest_score"], score_source=previous["score_source"], version=int(previous["version"]), undo_token=None)
                if str(current["status"]) not in {"offered", "pending_triage"}:
                    raise TriageConflictError("paper has already been triaged")
                settings = await conn.fetchrow(
                    "SELECT personalization_config FROM user_settings WHERE tenant_id=$1 AND user_id=$2", tenant, user
                )
                config = (settings["personalization_config"] if settings else {}) or {}
                if isinstance(config, str):
                    config = json.loads(config)
                training_help = bool(config.get("training_help", False))
                score, source = self._score(request, training_help)
                action = request.action
                status = {"accept": "accepted", "reject": "rejected", "defer": "deferred"}[action]
                item = await conn.fetchrow(
                    "SELECT id FROM daily_list_items WHERE paper_id=$1 AND tenant_id=$2 AND user_id=$3 ORDER BY created_at DESC LIMIT 1",
                    paper, tenant, user,
                )
                daily_list_item_id = item["id"] if item is not None else None
                decision_id = uuid4()
                version = int(current["version"]) + 1
                await conn.execute(
                    "UPDATE papers SET status=$1::paper_status, version=$2, updated_at=$3 WHERE id=$4 AND tenant_id=$5 AND user_id=$6",
                    status, version, now, paper, tenant, user,
                )
                if daily_list_item_id is not None:
                    # Sinkronkan status item harian agar pengingat dan seleksi otonom
                    # tidak lagi menghitung paper yang sudah ditriase.
                    await conn.execute(
                        "UPDATE daily_list_items SET triage_state=$1, updated_at=$2, version=version+1 WHERE id=$3 AND tenant_id=$4 AND user_id=$5",
                        status, now, daily_list_item_id, tenant, user,
                    )
                await conn.execute(
                    """INSERT INTO triage_decisions (id, tenant_id, user_id, paper_id, daily_list_item_id, action, interest_score, score_source, client_mutation_id, created_at, updated_at, version)
                       VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$10,$11)""",
                    decision_id, tenant, user, paper, daily_list_item_id, action, score, source, idempotency_key, now, version,
                )
                await conn.execute(
                    """INSERT INTO training_examples (id, tenant_id, user_id, paper_revision_id, interest_score, label_source, label_definition_version, created_at, updated_at)
                       VALUES ($1,$2,$3,$4,$5,$6,'f134-t05',$7,$7)""",
                    uuid4(), tenant, user, str(paper), score, source, now,
                )
                if action == "accept":
                    report_job_id = uuid4()
                    pipeline_version = await resolve_pipeline_version(conn, tenant, user, None)
                    business_key = f"report:{pipeline_version}:{paper}"
                    accept_idempotency = f"triage-accept:{paper}"
                    await conn.execute(
                        """INSERT INTO job_queue (
                            job_id, tenant_id, user_id, job_type, business_key, idempotency_key,
                            payload_ref, contract_version, status, priority, correlation_id,
                            next_attempt_at, created_at, updated_at, version
                        ) VALUES (
                            $1, $2, $3, 'report_generation_v2', $4, $5,
                            $6, 'core.v1', 'queued', 10, $7,
                            $8, $8, $8, 1
                        )
                        ON CONFLICT (user_id, job_type, business_key, idempotency_key)
                        DO UPDATE SET updated_at = now()""",
                        report_job_id, tenant, user, business_key, accept_idempotency,
                        f"postgres://triage/{decision_id}", correlation_id, now,
                    )
                if action == "reject":
                    await conn.execute(
                        "INSERT INTO exclusions (id, tenant_id, user_id, paper_id, reason, created_at, updated_at) VALUES ($1,$2,$3,$4,'user_rejected',$5,$5) ON CONFLICT (user_id,paper_id) DO NOTHING",
                        uuid4(), tenant, user, paper, now,
                    )
                if not training_help:
                    proxy_range = [1, 6] if action == "reject" else [7, 10]
                    await conn.execute(
                        """INSERT INTO job_queue (job_id, tenant_id, user_id, job_type, business_key, idempotency_key, payload_ref, contract_version, status, correlation_id, created_at, updated_at)
                           VALUES ($1,$2,$3,'triage.proxy_interest_score',$4,$5,$6,'1.0','queued',$7,$8,$8)
                           ON CONFLICT (user_id,job_type,business_key,idempotency_key) DO NOTHING""",
                        uuid4(), tenant, user, f"triage-score:{decision_id}", idempotency_key,
                        json.dumps({"decision_id": str(decision_id), "score_range": proxy_range}),
                        correlation_id, now,
                    )
                await conn.execute(
                    """INSERT INTO audit_log (id, tenant_id, user_id, event_type, entity_type, entity_id, reason, metadata, correlation_id, created_at, updated_at)
                       VALUES ($1,$2,$3,'triage_applied','paper',$4,$5,$6::jsonb,$7,$8,$8)""",
                    uuid4(), tenant, user, str(paper), action, json.dumps({"score_source": source, "decision_id": str(decision_id)}), correlation_id, now,
                )
                await conn.execute("DELETE FROM audit_log WHERE tenant_id=$1 AND user_id=$2 AND created_at < $3", tenant, user, now - timedelta(days=30))
        return TriageResult(paper_id=paper_id, action=action, interest_score=score, score_source=source, version=version, undo_token=self._token(decision_id, paper, user, now + timedelta(seconds=60)))

    async def undo(self, *, tenant_id: str, user_id: str, paper_id: str, undo_token: str, correlation_id: UUID) -> None:
        tenant, user, paper = self._uuid(tenant_id), self._uuid(user_id), self._uuid(paper_id)
        decision_id = self._verify_token(undo_token, paper, user)
        now = self._now()
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                decision = await conn.fetchrow("SELECT action, daily_list_item_id FROM triage_decisions WHERE id=$1 AND tenant_id=$2 AND user_id=$3 AND paper_id=$4 FOR UPDATE", decision_id, tenant, user, paper)
                if decision is None:
                    raise TriageUndoError("triage decision not found")
                updated = await conn.execute("UPDATE papers SET status='pending_triage', version=version+1, updated_at=$1 WHERE id=$2 AND tenant_id=$3 AND user_id=$4 AND status IN ('accepted','deferred','rejected')", now, paper, tenant, user)
                if updated.endswith("0"):
                    raise TriageConflictError("paper cannot be undone")
                if decision["daily_list_item_id"] is not None:
                    # Kembalikan item harian ke keadaan ditawarkan setelah undo.
                    await conn.execute("UPDATE daily_list_items SET triage_state='offered', updated_at=$1, version=version+1 WHERE id=$2 AND tenant_id=$3 AND user_id=$4", now, decision["daily_list_item_id"], tenant, user)
                if str(decision["action"]) == "reject":
                    await conn.execute("DELETE FROM exclusions WHERE tenant_id=$1 AND user_id=$2 AND paper_id=$3", tenant, user, paper)
                await conn.execute("INSERT INTO audit_log (id,tenant_id,user_id,event_type,entity_type,entity_id,correlation_id,created_at,updated_at) VALUES ($1,$2,$3,'triage_undone','paper',$4,$5,$6,$6)", uuid4(), tenant, user, str(paper), correlation_id, now)

    async def list_audit(self, *, tenant_id: str, user_id: str) -> list[dict[str, object]]:
        rows = await self._pool.fetch("SELECT id,event_type,entity_type,entity_id,reason,metadata,created_at FROM audit_log WHERE tenant_id=$1 AND user_id=$2 AND created_at >= $3 ORDER BY created_at DESC,id DESC", self._uuid(tenant_id), self._uuid(user_id), self._now() - timedelta(days=30))
        return [dict(row) for row in rows]
