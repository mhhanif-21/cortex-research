"""Komposisi handler job compute worker untuk seluruh mode runtime."""

from __future__ import annotations

import os
from collections.abc import Awaitable, Callable

from compute_worker.domain.router import JobRouter
from compute_worker.service.arxiv_daily_counter import ArxivDailyCountJobHandler
from compute_worker.service.daily_discovery_handler import DailyDiscoveryJobHandler
from compute_worker.service.daily_reminder_handler import DailyReminderJobHandler
from compute_worker.service.inactivity_generation_handler import InactivityGenerationJobHandler
from compute_worker.service.personalization_scoring_service import ProxyInterestScoreJobHandler
from compute_worker.service.personalization_training_handler import PersonalizationTrainingJobHandler
from compute_worker.service.translation_handler import TranslationJobHandler
from compute_worker.service.v2_report_handler import V2ReportJobHandler

PoolProvider = Callable[[], Awaitable[object]]


def build_job_router(
    pool_provider: PoolProvider,
    worker_id: str | None = None,
    runtime_mode: str = "local",
) -> JobRouter:
    """Mendaftarkan seluruh handler nyata melalui satu komposisi runtime."""

    router = JobRouter()
    if runtime_mode.strip().casefold() != "production":
        from compute_worker.adapters.gemini_provider import GeminiAdapter
        from compute_worker.domain.llm_lineage import FilesystemLlmCallLogRepository
        from compute_worker.integration.private_artifact_store import FilesystemPrivateArtifactStore
        from compute_worker.service.llm_call_logging import LlmCallLogger, LoggedReportGenerationPort
        from compute_worker.service.report_source_resolver import PrivateReportSourceResolver
        from compute_worker.service.report_state_graph import RealReportJobHandler, ReportStateGraph

        lineage_repository = FilesystemLlmCallLogRepository.from_environment()
        lineage_logger = LlmCallLogger(lineage_repository)
        provider = LoggedReportGenerationPort(
            GeminiAdapter(),
            lineage_logger,
            provider_name="gemini",
        )
        graph = ReportStateGraph(
            provider,
            validation_recorder=lineage_logger.record_validation,
            reconciliation_recorder=lineage_logger.reconcile_if_unknown,
        )
        resolver = PrivateReportSourceResolver(FilesystemPrivateArtifactStore.from_environment())
        router.register("report_generation", RealReportJobHandler(graph, resolver))

    inactivity_handler = InactivityGenerationJobHandler(pool_provider)
    daily_handler = DailyDiscoveryJobHandler(pool_provider)
    reminder_handler = DailyReminderJobHandler(pool_provider)
    router.register("inactivity_autonomous_generation", inactivity_handler)
    router.register("inactivity_summary", inactivity_handler)
    router.register("daily_fetch", daily_handler)
    router.register("rank_candidates", daily_handler)
    router.register("daily_reminder", reminder_handler)
    router.register("translation_batch", TranslationJobHandler(pool_provider))
    router.register("triage.proxy_interest_score", ProxyInterestScoreJobHandler(pool_provider))
    router.register(
        "personalization_model_training",
        PersonalizationTrainingJobHandler(pool_provider),
    )
    router.register("arxiv_daily_count", ArxivDailyCountJobHandler(pool_provider))
    from compute_worker.service.format_studio.handler import FormatStudioJobHandler
    router.register("format_studio", FormatStudioJobHandler(pool_provider))
    from compute_worker.service.format_studio.report_handler import CustomFormatReportJobHandler
    custom_handler = CustomFormatReportJobHandler(pool_provider)
    router.register("custom_format_report", custom_handler)

    v2_handler = V2ReportJobHandler(
        pool_provider,
        worker_id=(worker_id or os.getenv("WORKER_ID", "").strip() or "worker-runtime"),
    )
    router.register("report_generation_v2", v2_handler)
    router.report_notifier = ReportFailureDispatcher({"report_generation_v2": v2_handler, "custom_format_report": custom_handler})
    return router


class ReportFailureDispatcher:
    """Mengarahkan notifikasi terminal ke handler laporan sesuai tipe job yang terdaftar."""

    def __init__(self, handlers):
        """Mengikat handler tanpa memperluas notifikasi ke job nonlaporan."""
        self.handlers = handlers

    async def notify_report_failed(self, job):
        """Mengirim notifikasi dengan aturan idempotency inbox yang sudah digunakan."""
        handler = self.handlers.get(job.type)
        if handler:
            await handler.notify_report_failed(job)
