"""Handler job Studio yang memisahkan HTTP, kerja model dan transaksi checkpoint."""

import logging
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from compute_worker.domain.job import JobExecutionResult
from compute_worker.integration.supabase_report_asset_store import SupabasePrivateReportAssetStore
from persistence.format_studio import StudioRepository, StudioConflictError, StudioNotFoundError
from .conversation import StudioConversation
from .durable_sources import DurableStudioSources
from .durable_storage import AsyncpgStudioStore, assert_job_lease
from .provider import production_provider
from .sources import StudioSources
from .storage import StudioStore

LOGGER = logging.getLogger(__name__)


class FormatStudioJobHandler:
    """Memulihkan state lintas invocation dengan lease antrean yang sudah dipakai aplikasi."""

    def __init__(self, pool_provider, *, provider_factory=production_provider, sources_factory=None, asset_store_factory=None):
        """Menyediakan batas injeksi jaringan untuk tes tanpa mengganti mesin produksi."""
        self.pool_provider = pool_provider
        self.provider_factory = provider_factory
        self.sources_factory = sources_factory
        self.asset_store_factory = asset_store_factory or SupabasePrivateReportAssetStore.from_environment

    async def handle(self, job, context):
        """Menjalankan satu command; provider pause menyelesaikan job sambil mempertahankan Studio."""
        if getattr(job, "payload_ref", None) == "warmup" or getattr(job, "business_key", None) == "studio:warmup":
            return JobExecutionResult.success()
        repository = StudioRepository(await self.pool_provider(), job.tenant_id, job.user_id)
        command = await repository.command(job.id)
        if command["status"] in {"succeeded", "paused", "failed"}:
            return JobExecutionResult.success()
        try:
            async with repository.pool.acquire() as conn:
                async with conn.transaction():
                    await assert_job_lease(conn, job, context.worker_id)
                    await conn.execute("UPDATE format_studio_commands SET status='running',updated_at=now() WHERE id=$1", job.id)
            room = await repository.room(command["room_id"])
            initial_run_id = room.get("active_run")
            provider = self.provider_factory()
            health = room.get("provider_health", {})
            provider.cooldowns = health.get("cooldowns", {})
            provider.failures = health.get("failures", {})
            provider.failure_kinds = health.get("failure_kinds", {})
            provider.last_request_at = health.get("last_request_at", 0.0)
            store = AsyncpgStudioStore(repository, room, job, context.worker_id, provider)
            with TemporaryDirectory(prefix="cortex-studio-") as directory:
                if self.sources_factory:
                    sources = self.sources_factory(room)
                else:
                    local = StudioSources(StudioStore(Path(directory)))
                    sources = DurableStudioSources(local, room, job.tenant_id, job.user_id, self.asset_store_factory(),
                                                   attempt_key=f"{job.id}:{job.attempt_count}")
                service = StudioConversation(store, sources, provider)
                try:
                    await self._execute(service, command, room)
                    await store.checkpoint(room)
                finally:
                    if isinstance(sources, DurableStudioSources):
                        try:
                            await asyncio.shield(asyncio.wait_for(self._cleanup_uploads(sources, repository, command), timeout=10))
                        except Exception as error:
                            LOGGER.warning("Studio source cleanup deferred", extra={"job_id": str(job.id), "error_category": type(error).__name__})
            paused = room["state"] in {"paused_provider", "paused_quota"}
            run = room["runs"].get(room.get("active_run")) or {}
            run_changed = command["kind"] == "continue" or room.get("active_run") != initial_run_id
            failed = room["state"] == "failed_provider" or (run_changed and run.get("status") in {"failed_provider", "failed_quality", "failed_source"})
            status = "paused" if paused else "failed" if failed else "succeeded"
            await self._finish(repository, job, context, status, {
                "room_version": room["version"], "state": room["state"],
                "run_id": room.get("active_run"), "published": room.get("published"),
            }, run.get("failure") if failed else None)
            return JobExecutionResult.success()
        except StudioConflictError:
            await self._finish(repository, job, context, "failed", None, "STUDIO_CONFLICT")
            return JobExecutionResult.success()
        except (StudioNotFoundError, ValueError, KeyError):
            await self._finish(repository, job, context, "failed", None, "STUDIO_INPUT_REJECTED")
            return JobExecutionResult.success()
        except (httpx.HTTPError, OSError):
            await self._finish(repository, job, context, "failed", None, "SOURCE_UNAVAILABLE")
            return JobExecutionResult.success()
        except Exception as error:
            LOGGER.warning("Studio command interrupted", extra={"job_id": str(job.id), "error_category": type(error).__name__})
            return JobExecutionResult.retryable_failure("STUDIO_INTERRUPTED")

    async def _cleanup_uploads(self, sources, repository, command):
        """Merekonsiliasi manifest sesudah checkpoint tanpa menahan transaksi saat akses Storage."""
        saved_room = await repository.room(command["room_id"])
        await sources.reconcile_uploads(saved_room)

    async def _execute(self, service, command: dict, room: dict) -> None:
        """Memisahkan semantik chat, attachment, resume dan persetujuan eksplisit."""
        owner, identifier = room["owner_id"], room["id"]
        kind, payload = command["kind"], command["payload"]
        if kind == "attach":
            await service.attach(owner, identifier, payload["reference"])
        elif kind == "chat":
            room["requires_explicit_publication"] = True
            request_id = str(command["idempotency_key"])
            seen = any(message.get("request_id") == request_id for message in room["messages"])
            if seen and (room.get("pending_chat") or room["state"] in {"preview_running", "paused_provider", "paused_quota"}):
                await service.continue_room(owner, identifier)
            else:
                await service.chat(owner, identifier, payload["text"], request_id)
        elif kind == "continue":
            await service.continue_room(owner, identifier)
        elif kind == "summarize":
            service._summarize(room)
        elif kind == "warmup":
            return
        elif kind == "publish":
            summary = room.get("summary") or {}
            if (payload["specification_hash"] != summary.get("spec_hash")
                    or payload["summary_hash"] != summary.get("summary_hash")):
                raise StudioConflictError("Approval changed")
            service._publish(room)
        else:
            raise ValueError("Unknown Studio command")

    async def _finish(self, repository, job, context, status, result, failure_code=None):
        """Menyelesaikan command hanya sebelum lease berakhir dan tanpa isi exception provider."""
        import json
        async with repository.pool.acquire() as conn:
            async with conn.transaction():
                await assert_job_lease(conn, job, context.worker_id)
                await conn.execute(
                    "UPDATE format_studio_commands SET status=$1,result=$2::jsonb,failure_code=$3,updated_at=now() WHERE id=$4",
                    status, json.dumps(result) if result else None, failure_code, job.id,
                )
