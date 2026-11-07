"""Batas transaksi asyncpg untuk triage T05 persisten, label, pengecualian, dan audit."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
from datetime import datetime, timedelta, timezone
from typing import Callable
from uuid import UUID, uuid4
from persistence.report_admission import ReportQuotaExceeded, ensure_report_capacity, lock_report_account

import asyncpg

from contracts.api.v1.papers import TriageRequest, TriageResult
from contracts.redaction import redact_sensitive_fields
from core_service.domain.identifier import parse_uuid
from core_service.domain.job_queue_enqueue import enqueue_job
from persistence.report_format_selection import resolve_report_format, enqueue_selected_report


def _configured_manual_daily_quota() -> int | None:
    """Membaca batas laporan manual harian; None berarti pendebitan tidak diaktifkan."""

    raw = os.getenv("MANUAL_REPORT_DAILY_QUOTA", "").strip()
    if not raw:
        return None
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError("MANUAL_REPORT_DAILY_QUOTA must be an integer from 1 to 100") from exc
    if not 1 <= value <= 100:
        raise ValueError("MANUAL_REPORT_DAILY_QUOTA must be an integer from 1 to 100")
    return value


class TriageNotFoundError(ValueError):
    """Raised for a paper outside the active tenant/user scope."""


class TriageConflictError(ValueError):
    """Raised when another successful triage has already finalized the paper."""


class TriageUndoError(ValueError):
    """Raised for an invalid, cross-user, or expired undo token."""


class AsyncpgTriageRepository:
    """Apply and undo one paper decision atomically; every decision remains append-only."""

    def __init__(
        self,
        pool: asyncpg.Pool,
        undo_secret: str,
        now: Callable[[], datetime] | None = None,
        manual_daily_quota: int | None = None,
    ) -> None:
        """Mengikat pool, undo_secret, now, manual_daily_quota untuk operasi AsyncpgTriageRepository."""
        self._pool = pool
        self._secret = undo_secret.encode("utf-8")
        self._now = now or (lambda: datetime.now(timezone.utc))
        self._manual_daily_quota = (
            manual_daily_quota if manual_daily_quota is not None else _configured_manual_daily_quota()
        )

    @staticmethod
    def _uuid(value: str) -> UUID:
        """Mengubah identifier scope triase menjadi UUID tervalidasi."""

        return parse_uuid(value, error_message="triage scope identifiers must be UUIDs")

    def _token(self, decision_id: UUID, paper_id: UUID, user_id: UUID, expires_at: datetime) -> str:
        """Membuat token undo bertanda tangan yang terikat pada keputusan, paper dan pengguna."""
        payload = {"decision_id": str(decision_id), "paper_id": str(paper_id), "user_id": str(user_id), "exp": expires_at.isoformat()}
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        signature = hmac.new(self._secret, encoded, hashlib.sha256).hexdigest()
        return base64.urlsafe_b64encode(encoded + b"." + signature.encode("ascii")).decode("ascii").rstrip("=")

    def _verify_token(self, token: str, paper_id: UUID, user_id: UUID) -> UUID:
        """Memverifikasi tanda tangan, scope dan kedaluwarsa token undo triase."""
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
        """Memvalidasi skor manual atau menetapkan sumber skor proxy sesuai pengaturan latih."""
        if training_help:
            if request.interest_score is None:
                raise ValueError("interest_score is required when training_help is enabled")
            return request.interest_score, "manual"
        if request.interest_score is not None:
            raise ValueError("interest_score must be omitted when proxy scoring is enabled")
        return None, "llm_proxy"

    async def apply(
        self, *, tenant_id: str, user_id: str, paper_id: str, request: TriageRequest,
        idempotency_key: str, correlation_id: UUID,
    ) -> TriageResult:
        """Menerapkan triage paper secara transaksional beserta token undo."""
        correlation_id = parse_uuid(str(correlation_id), error_message="correlation_id must be a UUID")
        tenant, user, paper = self._uuid(tenant_id), self._uuid(user_id), self._uuid(paper_id)
        now = self._now()
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                await lock_report_account(conn, tenant, user)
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
                action = request.action
                quota_deferred = False
                if action == "accept":
                    try:
                        await ensure_report_capacity(conn, tenant, user, limit=self._manual_daily_quota)
                    except ReportQuotaExceeded:
                        action = "defer"
                        quota_deferred = True
                score, source = self._score(request, training_help)
                status = {"accept": "accepted", "reject": "rejected", "defer": "deferred"}[action]
                decision = {"accept": "selected", "reject": "rejected", "defer": "undecided"}[action]
                decision_actor = "unknown" if action == "defer" else "user"
                item = await conn.fetchrow(
                    "SELECT id FROM daily_list_items WHERE paper_id=$1 AND tenant_id=$2 AND user_id=$3 ORDER BY created_at DESC LIMIT 1",
                    paper, tenant, user,
                )
                daily_list_item_id = item["id"] if item is not None else None
                decision_id = uuid4()
                version = int(current["version"]) + 1
                await conn.execute(
                    "UPDATE papers SET status=$1::paper_status, decision=$2, decision_actor=$3, decided_at=$4, version=$5, updated_at=$4 WHERE id=$6 AND tenant_id=$7 AND user_id=$8",
                    status, decision, decision_actor, now, version, paper, tenant, user,
                )
                if daily_list_item_id is not None:
                    # Sinkronkan status item harian agar pengingat dan seleksi otonom
                    # tidak lagi menghitung paper yang sudah ditriase.
                    await conn.execute(
                        "UPDATE daily_list_items SET triage_state=$1, decision=$2, decision_actor=$3, decided_at=$4, updated_at=$4, version=version+1 WHERE id=$5 AND tenant_id=$6 AND user_id=$7",
                        status, decision, decision_actor, now, daily_list_item_id, tenant, user,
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
                    selection = await resolve_report_format(conn, tenant, user)
                    pipeline_version = selection.pipeline_version
                    business_key = f"report:{pipeline_version}:{paper}"
                    accept_idempotency = f"triage-accept:{paper}"
                    await enqueue_selected_report(
                        conn, selection=selection, paper_id=paper,
                        tenant_id=tenant,
                        user_id=user,
                        job_type="report_generation_v2",
                        business_key=business_key,
                        idempotency_key=accept_idempotency,
                        payload_ref=f"postgres://triage/{decision_id}",
                        priority=10,
                        next_attempt_at=now,
                        correlation_id=correlation_id,
                        conflict="touch_now",
                    )
                if action == "reject":
                    await conn.execute(
                        "INSERT INTO exclusions (id, tenant_id, user_id, paper_id, reason, created_at, updated_at) VALUES ($1,$2,$3,$4,'user_rejected',$5,$5) ON CONFLICT (user_id,paper_id) DO NOTHING",
                        uuid4(), tenant, user, paper, now,
                    )
                if not training_help:
                    proxy_range = [1, 6] if action == "reject" else [7, 10]
                    await enqueue_job(
                        conn,
                        tenant_id=tenant,
                        user_id=user,
                        job_type="triage.proxy_interest_score",
                        business_key=f"triage-score:{decision_id}",
                        idempotency_key=idempotency_key,
                        payload_ref=json.dumps(
                            {"decision_id": str(decision_id), "score_range": proxy_range}
                        ),
                        contract_version="1.0",
                        correlation_id=correlation_id,
                        conflict="nothing",
                    )
                await conn.execute(
                    """INSERT INTO audit_log (id, tenant_id, user_id, event_type, entity_type, entity_id, reason, metadata, correlation_id, created_at, updated_at)
                       VALUES ($1,$2,$3,'triage_applied','paper',$4,$5,$6::jsonb,$7,$8,$8)""",
                    uuid4(), tenant, user, str(paper), action, json.dumps({"score_source": source, "decision_id": str(decision_id), "quota_deferred": quota_deferred}), correlation_id, now,
                )
                await conn.execute("DELETE FROM audit_log WHERE tenant_id=$1 AND user_id=$2 AND created_at < $3", tenant, user, now - timedelta(days=30))
        return TriageResult(paper_id=paper_id, action=action, interest_score=score, score_source=source, version=version, undo_token=self._token(decision_id, paper, user, now + timedelta(seconds=60)))

    async def undo(self, *, tenant_id: str, user_id: str, paper_id: str, undo_token: str, correlation_id: UUID) -> None:
        """Membatalkan triage paper secara transaksional berdasarkan token undo."""
        correlation_id = parse_uuid(str(correlation_id), error_message="correlation_id must be a UUID")
        tenant, user, paper = self._uuid(tenant_id), self._uuid(user_id), self._uuid(paper_id)
        decision_id = self._verify_token(undo_token, paper, user)
        now = self._now()
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                decision = await conn.fetchrow("SELECT action, daily_list_item_id FROM triage_decisions WHERE id=$1 AND tenant_id=$2 AND user_id=$3 AND paper_id=$4 FOR UPDATE", decision_id, tenant, user, paper)
                if decision is None:
                    raise TriageUndoError("triage decision not found")
                updated = await conn.execute("UPDATE papers SET status='pending_triage', decision='undecided', decision_actor='unknown', decided_at=NULL, version=version+1, updated_at=$1 WHERE id=$2 AND tenant_id=$3 AND user_id=$4 AND status IN ('accepted','deferred','rejected')", now, paper, tenant, user)
                if updated.endswith("0"):
                    raise TriageConflictError("paper cannot be undone")
                if decision["daily_list_item_id"] is not None:
                    # Kembalikan item harian ke keadaan ditawarkan setelah undo.
                    await conn.execute("UPDATE daily_list_items SET triage_state='offered', decision='undecided', decision_actor='unknown', decided_at=NULL, updated_at=$1, version=version+1 WHERE id=$2 AND tenant_id=$3 AND user_id=$4", now, decision["daily_list_item_id"], tenant, user)
                if str(decision["action"]) == "reject":
                    await conn.execute("DELETE FROM exclusions WHERE tenant_id=$1 AND user_id=$2 AND paper_id=$3", tenant, user, paper)
                await conn.execute("INSERT INTO audit_log (id,tenant_id,user_id,event_type,entity_type,entity_id,correlation_id,created_at,updated_at) VALUES ($1,$2,$3,'triage_undone','paper',$4,$5,$6,$6)", uuid4(), tenant, user, str(paper), correlation_id, now)

    async def list_audit(self, *, tenant_id: str, user_id: str) -> list[dict[str, object]]:
        """Mendaftar catatan audit triage pengguna dalam 30 hari terakhir."""
        rows = await self._pool.fetch("SELECT id,event_type,entity_type,entity_id,reason,metadata,created_at FROM audit_log WHERE tenant_id=$1 AND user_id=$2 AND created_at >= $3 ORDER BY created_at DESC,id DESC", self._uuid(tenant_id), self._uuid(user_id), self._now() - timedelta(days=30))
        result = []
        for row in rows:
            entry = dict(row)
            metadata = entry["metadata"]
            if isinstance(metadata, str):
                metadata = json.loads(metadata)
            entry["metadata"] = redact_sensitive_fields(metadata) if isinstance(metadata, dict) else {}
            result.append(entry)
        return result
