"""Worker handler and composition factory for ``report_generation_v2``."""

from __future__ import annotations

import logging
import os
from collections.abc import Awaitable, Callable

from compute_worker.domain.job import Job, JobOutcome, JobExecutionResult
from compute_worker.domain.router import JobContext, JobHandler
from contracts.report_formats import (
    PIPELINE_VERSION_SOURCE_READTHROUGH,
    pipeline_version_from_business_key,
)
from compute_worker.integration.gemini_stage_transport import (
    configured_gemini_stage_transport,
)
from compute_worker.service.report_formats.errors import ReportFormatError
from compute_worker.service.report_formats.execution import FormatReportExecutionService
from compute_worker.service.report_formats.persistence import AsyncpgFormatArtifactWriter
from compute_worker.integration.v2_report_source import (
    AsyncpgV2NormalizedPaperLoader,
    V2ReportAlreadyCommittedError,
    V2SourceStateError,
)
from compute_worker.integration.supabase_report_asset_store import SupabasePrivateReportAssetStore
from compute_worker.integration.arxiv_html_acquirer import FullTextHtmlUnavailableError
from compute_worker.service.gemini_stage_fallback import (
    DEFAULT_MAX_INPUT_CHARACTERS,
    DEFAULT_PROVIDER_REQUEST_CAP,
    ProviderRequestBudget,
)
from compute_worker.service.gemini_route_router import (
    AsyncpgLlmRouteLedger,
    AsyncpgModelRouteResolver,
    GeminiRouteRouter,
)
from compute_worker.service.html_report_pipeline import HtmlSinglePaperReportGraph
from compute_worker.service.html_paper_normalizer import HtmlNormalizationError
from compute_worker.service.v2_report_notifications import (
    AsyncpgV2ReportNotificationAdapter,
)
from compute_worker.service.v2_report_persistence import (
    AsyncpgV2ArtifactWriterRepository,
    V2ArtifactStateError,
    V2ArtifactValidationError,
    V2ArtifactWriter,
)
from compute_worker.service.v2_report_execution import V2ReportExecutionService


LOGGER = logging.getLogger(__name__)


class V2ReportJobHandler(JobHandler):
    """Build one isolated v2 service per pool and classify expected failures."""

    def __init__(
        self,
        pool_provider: Callable[[], Awaitable[object]],
        *,
        worker_id: str,
        transport_factory: Callable[[], object] | None = None,
        source_loader_factory: Callable[[object], object] | None = None,
        asset_store_factory: Callable[[], object] | None = None,
    ) -> None:
        if not worker_id.strip():
            raise ValueError("worker_id is required")
        self._pool_provider = pool_provider
        self._worker_id = worker_id
        self._transport_factory = transport_factory
        self._source_loader_factory = source_loader_factory
        self._asset_store_factory = asset_store_factory
        self._service: V2ReportExecutionService | None = None
        self._format_service: FormatReportExecutionService | None = None
        self._notification_adapter: AsyncpgV2ReportNotificationAdapter | None = None

    async def handle(self, job: Job, context: JobContext) -> JobOutcome | JobExecutionResult:
        """Return a queue-owned outcome; never let expected v2 errors become worker crashes."""

        try:
            service = await self._get_service()
            pipeline_version = pipeline_version_from_business_key(job.business_key)
            if pipeline_version == PIPELINE_VERSION_SOURCE_READTHROUGH:
                return await service.handle(job, context)
            assert self._format_service is not None
            return await self._format_service.handle(job, context)
        except V2ReportAlreadyCommittedError:
            LOGGER.warning(
                "V2 report skipped because a committed report already exists job_id=%s error_category=REPORT_ALREADY_COMMITTED",
                job.id,
            )
            return JobExecutionResult.terminal_failure(failure_code="REPORT_ALREADY_COMMITTED")
        except FullTextHtmlUnavailableError:
            LOGGER.warning(
                "V2 source acquisition permanently failed: no HTML source available job_id=%s error_category=FULL_TEXT_HTML_UNAVAILABLE",
                job.id,
            )
            return JobExecutionResult.terminal_failure(failure_code="FULL_TEXT_HTML_UNAVAILABLE")
        except HtmlNormalizationError:
            LOGGER.warning(
                "V2 source normalization is retryable job_id=%s error_category=SOURCE_NORMALIZATION_FAILED",
                job.id,
            )
            return JobExecutionResult.retryable_failure(failure_code="SOURCE_NORMALIZATION_FAILED")
        except (V2ArtifactValidationError, ValueError) as exc:
            if "model route" in str(exc).lower():
                failure_code = "MODEL_ROUTE_INVALID"
            elif isinstance(exc, V2ArtifactValidationError):
                failure_code = "REPORT_QUALITY_FAILED"
            else:
                failure_code = "VALIDATION_ERROR"
            LOGGER.warning(
                "V2 report rejected before publication job_id=%s error_category=%s",
                job.id,
                failure_code,
            )
            return JobExecutionResult.terminal_failure(failure_code=failure_code)
        except (V2ArtifactStateError, V2SourceStateError) as exc:
            LOGGER.warning(
                "V2 report execution is retryable job_id=%s error_category=%s",
                job.id,
                _safe_error_category(exc),
            )
            return JobExecutionResult.retryable_failure(failure_code="SOURCE_UNAVAILABLE")
        except ReportFormatError as exc:
            LOGGER.warning(
                "Format report rejected before publication job_id=%s error_category=REPORT_QUALITY_FAILED",
                job.id,
            )
            return JobExecutionResult.terminal_failure(failure_code="REPORT_QUALITY_FAILED")
        except Exception as exc:
            if "model route" in str(exc).lower():
                LOGGER.error(
                    "V2 report rejected due to invalid model route configuration job_id=%s error_category=MODEL_ROUTE_INVALID",
                    job.id,
                )
                return JobExecutionResult.terminal_failure(failure_code="MODEL_ROUTE_INVALID")
            # Provider/source/network/database details are deliberately not
            # emitted.  The queue remains responsible for bounded retry.
            LOGGER.error(
                "V2 report execution failed job_id=%s error_category=%s",
                job.id,
                _safe_error_category(exc),
            )
            return JobExecutionResult.retryable_failure(failure_code="UNKNOWN_FAILURE")

    async def notify_report_failed(self, job: Job) -> None:
        """Expose the v2-only failure notification hook to LeaseManager."""

        if job.type != "report_generation_v2":
            return
        adapter = await self._get_notification_adapter()
        await adapter.notify_report_failed(job)

    async def _get_service(self) -> V2ReportExecutionService:
        if self._service is None:
            pool = await self._pool_provider()
            self._notification_adapter = AsyncpgV2ReportNotificationAdapter(pool)
            provider = GeminiRouteRouter(
                resolver=AsyncpgModelRouteResolver(pool),
                ledger=AsyncpgLlmRouteLedger(pool),
                transport=(self._transport_factory or configured_gemini_stage_transport)(),
                api_key=os.getenv("GEMINI_API_KEY", ""),
                live_approved=_live_provider_approved(),
                budget=ProviderRequestBudget(_read_positive_int(
                    "LLM_MAX_CALLS_PER_RUN", DEFAULT_PROVIDER_REQUEST_CAP
                )),
                max_input_characters=_read_positive_int(
                    "LLM_MAX_INPUT_CHARACTERS", DEFAULT_MAX_INPUT_CHARACTERS
                ),
            )
            graph = HtmlSinglePaperReportGraph(provider=provider)
            if self._asset_store_factory is not None:
                asset_store = self._asset_store_factory()
            elif os.getenv("WORKER_RUNTIME_MODE", "local").strip().casefold() == "production":
                asset_store = SupabasePrivateReportAssetStore.from_environment()
            else:
                asset_store = None
            writer = V2ArtifactWriter(
                AsyncpgV2ArtifactWriterRepository(pool),
                self._worker_id,
                report_notifier=self._notification_adapter,
                asset_store=asset_store,
            )
            source_loader = (self._source_loader_factory or AsyncpgV2NormalizedPaperLoader)(pool)
            self._service = V2ReportExecutionService(
                source_loader=source_loader,
                graph=graph,
                artifact_writer=writer,
            )
            self._format_service = FormatReportExecutionService(
                source_loader=source_loader,
                provider=provider,
                artifact_writer=AsyncpgFormatArtifactWriter(pool),
                worker_id=self._worker_id,
            )
        return self._service

    async def _get_notification_adapter(self) -> AsyncpgV2ReportNotificationAdapter:
        if self._notification_adapter is None:
            pool = await self._pool_provider()
            self._notification_adapter = AsyncpgV2ReportNotificationAdapter(pool)
        return self._notification_adapter


class V2ReportFailureNotifier:
    """Guard the generic LeaseManager hook so legacy jobs remain unchanged."""

    def __init__(self, handler: V2ReportJobHandler) -> None:
        self._handler = handler

    async def notify_report_failed(self, job: Job) -> None:
        if job.type == "report_generation_v2":
            await self._handler.notify_report_failed(job)


def _live_provider_approved() -> bool:
    """Require both the explicit provider mode and the owner smoke gate."""

    return (
        os.getenv("PROVIDER_MODE", "mock").strip().casefold() in {"live", "gemini"}
        and os.getenv("LIVE_PROVIDER_SMOKE_ENABLED", "false").strip().casefold() == "true"
        and os.getenv("TERMINAL_LIVE_GEMINI_APPROVED", "").strip().casefold() == "yes"
    )


def _read_positive_int(name: str, default: int) -> int:
    raw = os.getenv(name, str(default)).strip()
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc
    if value <= 0:
        raise ValueError(f"{name} must be positive")
    return value


def _safe_error_category(error: Exception) -> str:
    """Return a bounded category instead of exception/provider/source text."""

    name = error.__class__.__name__.casefold()
    if "timeout" in name:
        return "timeout"
    if "credential" in name or "approval" in name:
        return "provider_configuration"
    if "normal" in name or "source" in name:
        return "source_validation"
    if "state" in name or "database" in name:
        return "state_or_database"
    if "validation" in name or "value" in name:
        return "contract_validation"
    return "execution_error"


__all__ = [
    "V2ReportFailureNotifier",
    "V2ReportJobHandler",
]
