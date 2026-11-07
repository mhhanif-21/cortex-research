"""Generasi laporan custom biasa tanpa pemakaian ulang checkpoint Studio atau attempt lama."""

import logging
from pathlib import Path
from tempfile import TemporaryDirectory

from contracts.format_studio import FormatSpecification
from persistence.format_studio import StudioRepository, StudioConflictError, digest
from compute_worker.domain.job import JobExecutionResult
from compute_worker.integration.supabase_report_asset_store import SupabasePrivateReportAssetStore
from compute_worker.service.report_formats.persistence import AsyncpgFormatArtifactWriter
from compute_worker.service.v2_report_notifications import AsyncpgV2ReportNotificationAdapter
from compute_worker.service.v2_report_persistence import V2ArtifactWriter
from .custom_publication import prepare_publication
from .durable_storage import assert_job_lease
from .pipeline import StudioPipeline
from .provider import production_provider
from .sources import StudioSources
from .storage import StudioStore

LOGGER = logging.getLogger(__name__)


class CustomFormatReportJobHandler:
    """Memakai mesin yang sama dengan preview, tetapi selalu memulai generasi baru."""

    def __init__(self, pool_provider, *, provider_factory=production_provider, sources_factory=StudioSources,
                 asset_store_factory=SupabasePrivateReportAssetStore.from_environment):
        """Mengikat provider nyata dan batas injeksi jaringan yang dipakai pengujian."""
        self.pool_provider = pool_provider
        self.provider_factory = provider_factory
        self.sources_factory = sources_factory
        self.asset_store_factory = asset_store_factory

    async def handle(self, job, context):
        """Membatalkan laporan jika provider/quality gagal; retry infrastruktur mulai dari awal."""
        pool = await self.pool_provider()
        repo = StudioRepository(pool, job.tenant_id, job.user_id)
        try:
            command = await repo.command(job.id)
            if await pool.fetchval("SELECT 1 FROM reports WHERE job_id=$1 AND deleted_at IS NULL", job.id):
                return JobExecutionResult.success()
            payload = command["payload"]
            specification = FormatSpecification.model_validate(payload["specification"])
            if digest(specification.model_dump()) != payload["specification_hash"]:
                raise ValueError("Approved specification hash does not match")
            async with pool.acquire() as conn:
                async with conn.transaction():
                    await assert_job_lease(conn, job, context.worker_id)
                    await conn.execute("UPDATE format_studio_commands SET status='running',updated_at=now() WHERE id=$1", job.id)
            with TemporaryDirectory(prefix="cortex-custom-report-") as directory:
                store = StudioStore(Path(directory))
                room = store.create(str(job.user_id))
                room.update(id=payload["format_id"], specification=specification.model_dump(), spec_version=payload["revision"])
                sources = self.sources_factory(store)
                source = await sources.attach(payload["source_reference"])
                run = await StudioPipeline(store, sources, self.provider_factory()).generate(room, source["id"], mode="report")
                if run["status"] != "ready":
                    failures = {"failed_quality": "REPORT_QUALITY_FAILED", "failed_source": "SOURCE_CONTEXT_LIMIT",
                                "needs_clarification": "REPORT_VISUAL_UNAVAILABLE", "failed_provider": "PROVIDER_AUTH"}
                    failure = failures.get(run["status"], "PROVIDER_UNAVAILABLE")
                    await self._fail(repo, job, context, failure)
                    return JobExecutionResult.terminal_failure(failure)
                publication = prepare_publication(job, payload, run, source, store)
                writer = V2ArtifactWriter(AsyncpgFormatArtifactWriter(pool), context.worker_id,
                    report_notifier=AsyncpgV2ReportNotificationAdapter(pool),
                    asset_store=self.asset_store_factory() if publication.asset_records else None)
                await writer.persist_result(publication, job)
            return JobExecutionResult.success()
        except (ValueError, StudioConflictError):
            await self._fail(repo, job, context, "REPORT_INPUT_REJECTED")
            return JobExecutionResult.terminal_failure("REPORT_INPUT_REJECTED")
        except Exception as error:
            LOGGER.warning("Custom report interrupted", extra={"job_id": str(job.id), "error_category": type(error).__name__})
            return JobExecutionResult.retryable_failure("REPORT_INTERRUPTED")

    async def _fail(self, repo, job, context, failure):
        """Mencatat kegagalan aman sebelum queue menutup job dan status paper secara atomik."""
        async with repo.pool.acquire() as conn:
            async with conn.transaction():
                await assert_job_lease(conn, job, context.worker_id)
                await conn.execute("UPDATE format_studio_commands SET status='failed',failure_code=$1,updated_at=now() WHERE id=$2", failure, job.id)

    async def notify_report_failed(self, job) -> None:
        """Memakai inbox laporan existing setelah antrean menutup kegagalan terminal."""
        await AsyncpgV2ReportNotificationAdapter(await self.pool_provider()).notify_report_failed(job)
