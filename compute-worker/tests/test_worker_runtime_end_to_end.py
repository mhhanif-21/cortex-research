"""runtime-composition regressions."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
from uuid import uuid4

import httpx
import pytest

from compute_worker.app import get_job_router
from compute_worker.domain.job import Job, JobOutcome, JobStatus
from compute_worker.domain.router import JobContext
from compute_worker.domain.html_pipeline_prompt_registry import HtmlPipelinePromptRegistry
from compute_worker.integration.gemini_stage_transport import (
    GeminiStageHttpTransport,
    response_schema_for_v2,
)
from compute_worker.integration.arxiv_pdf_visual_extractor import PdfVisualError
from compute_worker.integration.v2_report_source import (
    AsyncpgV2NormalizedPaperLoader,
    V2ReportAlreadyCommittedError,
)
from compute_worker.service.html_paper_normalizer import (
    NormalizedPaper,
    SourcePosition,
    SourceSection,
)
from compute_worker.service.v2_report_handler import (
    V2ReportJobHandler,
)
from compute_worker.service.v2_report_execution import V2ReportExecutionService
from compute_worker.service.v2_report_persistence import V2ArtifactWriter


def _job(*, job_type: str = "report_generation_v2") -> Job:
    now = datetime.now(timezone.utc)
    return Job(
        job_id=uuid4(),
        tenant_id=uuid4(),
        user_id=uuid4(),
        job_type=job_type,
        business_key=f"report:html_single_paper_v2:{uuid4()}",
        status=JobStatus.RUNNING,
        attempt_count=1,
        lease_owner="worker-t01",
        lease_expires_at=now,
        heartbeat_at=now,
        correlation_id=uuid4(),
        created_at=now,
        updated_at=now,
    )


def _paper() -> NormalizedPaper:
    section = SourceSection(
        section_id="S1",
        heading="Introduction",
        source_heading_level=2,
        heading_level=2,
        parent_section_id=None,
        source_order=1,
        direct_text="A source-grounded introduction.",
        kind="content_section",
        excluded_reason=None,
        source_position=SourcePosition(line=1, column=0),
    )
    return NormalizedPaper(
        schema_id="normalized-paper",
        schema_version="2.0",
        pipeline_version="html_single_paper_v2",
        paper_identifier="2401.12345v1",
        title="Original English title",
        source_mode="native_arxiv_html",
        source_url="https://arxiv.org/html/2401.12345v1",
        source_hash="sha256:" + "a" * 64,
        source_outline=(section,),
        reportable_outline=(section,),
        visual_manifest=(),
        all_visuals=(),
        formulas=(),
        excluded_section_ids=(),
        source_text="A source-grounded introduction.",
    )


def test_t01_router_registers_v2_without_replacing_legacy_route():
    router = get_job_router()

    assert set(router._handlers) >= {"report_generation", "report_generation_v2"}
    assert router._handlers["report_generation"].__class__.__name__ == "RealReportJobHandler"
    assert isinstance(router._handlers["report_generation_v2"], V2ReportJobHandler)


@pytest.mark.asyncio
async def test_t01_gemini_transport_binds_v2_schema_and_normalizes_provider_envelope():
    seen: list[httpx.Request] = []
    response_payload = {
        "schema_id": "research-content-plan",
        "schema_version": "2.0",
        "key_findings": [],
        "visual_plan": [],
    }

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "finishReason": "STOP",
                        "content": {"parts": [{"text": json.dumps(response_payload)}]},
                    }
                ]
            },
        )

    transport = httpx.MockTransport(handler)
    client_factory = lambda **kwargs: httpx.AsyncClient(transport=transport, **kwargs)
    provider = GeminiStageHttpTransport(api_key="test-key", client_factory=client_factory)
    request_payload = HtmlPipelinePromptRegistry().build_request(
        stage="1a_content_plan",
        untrusted_input={"normalized_source": {"paper": {"title": "Original English title"}}},
    )

    response = await provider("gemini-test", request_payload, 2.0)

    assert response.status_code == 200
    assert json.loads(response.body) == response_payload
    assert seen[0].url.scheme == "https"
    assert seen[0].url.host == "generativelanguage.googleapis.com"
    assert "key" not in seen[0].url.params
    assert seen[0].headers["x-goog-api-key"] == "test-key"
    body = json.loads(seen[0].content)
    assert body["systemInstruction"]["parts"][0]["text"]
    assert body["contents"][0]["parts"][0]["text"] == json.dumps(
        request_payload["untrusted_input"], ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert body["generationConfig"]["responseSchema"]["type"] == "OBJECT"


def test_t01_v2_response_schema_is_available_for_each_graph_contract():
    for schema_id in (
        "research-content-plan@2.0",
        "research-structure-plan@2.0",
        "report-section-bodies@2.0",
        "research-report-quality@2.0",
        "research-compressed-signal@2.0",
    ):
        schema = response_schema_for_v2(schema_id)
        assert schema is not None
        assert schema["type"] == "OBJECT"
        assert schema["properties"]


@pytest.mark.asyncio
@pytest.mark.parametrize("paper_status", ["processing", "report_ready"])
async def test_t01_source_loader_is_tenant_scoped_and_keeps_original_source(paper_status):
    job = _job()
    paper_id = job.business_key.rsplit(":", 1)[-1]

    class Connection:
        async def fetchrow(self, query, received_id, tenant_id, user_id, pipeline_version):
            assert str(received_id) == paper_id
            assert tenant_id == job.tenant_id
            assert user_id == job.user_id
            return {
                "id": received_id,
                "tenant_id": tenant_id,
                "user_id": user_id,
                "arxiv_id": "2401.12345",
                "source_revision": "v1",
                "status": paper_status,
                "format_committed": False,
            }

    class Acquire:
        def __init__(self):
            self.connection = Connection()

        async def __aenter__(self):
            return self.connection

        async def __aexit__(self, *args):
            return None

    class Pool:
        def acquire(self):
            return Acquire()

    class Acquirer:
        identifiers: list[str] = []

        async def acquire(self, identifier):
            self.identifiers.append(identifier)
            return object()

    class Normalizer:
        def normalize(self, source):
            assert source is not None
            return _paper()

    class PdfAcquirer:
        async def acquire(self, identifier):
            raise PdfVisualError("pdf acquisition is not exercised in this unit test")

    acquirer = Acquirer()
    loaded, controlled = await AsyncpgV2NormalizedPaperLoader(
        Pool(),
        acquirer=acquirer,
        pdf_acquirer=PdfAcquirer(),
        normalizer=Normalizer(),
    ).load(job)

    assert acquirer.identifiers == ["2401.12345v1"]
    assert loaded.source_mode == "native_arxiv_html"
    assert loaded.title == "Original English title"
    assert controlled == {}


@pytest.mark.asyncio
async def test_t01_handler_maps_graph_provider_failure_to_queue_retry():
    job = _job()
    handler = V2ReportJobHandler(lambda: None, worker_id="worker-t01")

    class Service:
        async def handle(self, received_job, context):
            assert received_job.id == job.id
            assert context.worker_id == "worker-t01"
            return JobOutcome.RETRYABLE

    async def service():
        return Service()

    handler._get_service = service
    result = await handler.handle(
        job,
        JobContext(
            worker_id="worker-t01",
            correlation_id=job.correlation_id,
            deadline=datetime.now(timezone.utc),
        ),
    )

    assert result is JobOutcome.RETRYABLE


@pytest.mark.asyncio
async def test_t01_execution_stops_at_attempt_deadline_before_publication():
    job = _job()

    class Loader:
        async def load(self, received_job):
            assert received_job.id == job.id
            return _paper(), {}

    class Graph:
        async def execute(self, *, paper, controlled_asset_urls):
            del paper, controlled_asset_urls
            await asyncio.sleep(0.1)

    class Writer:
        called = False

        async def persist_result(self, publication, received_job, *, now):
            del publication, received_job, now
            self.called = True
            return JobOutcome.SUCCEEDED

    writer = Writer()
    outcome = await V2ReportExecutionService(
        source_loader=Loader(), graph=Graph(), artifact_writer=writer
    ).handle(
        job,
        JobContext(
            worker_id="worker-t01",
            correlation_id=job.correlation_id,
            deadline=datetime.now(timezone.utc),
        ),
    )

    assert outcome.outcome is JobOutcome.RETRYABLE
    assert outcome.failure_code == "DEADLINE_EXCEEDED"
    assert writer.called is False


@pytest.mark.asyncio
async def test_t01_v2_writer_notification_runs_only_after_successful_repository_result():
    job = _job()

    class Publication:
        def __init__(self):
            self.job_id = job.id
            self.tenant_id = job.tenant_id
            self.user_id = job.user_id

        def validate(self):
            return None

        def private_assets(self):
            return ()

    class Repository:
        committed = False

        async def persist_success(self, publication, received_job, worker_id, now):
            del publication, received_job, worker_id, now
            self.committed = True
            return JobOutcome.SUCCEEDED

    class Notifier:
        called_after_commit = False

        async def notify_report_complete(self, publication, received_job):
            del publication, received_job
            self.called_after_commit = repository.committed

    repository = Repository()
    notifier = Notifier()
    result = await V2ArtifactWriter(
        repository, "worker-t01", report_notifier=notifier
    ).persist_result(Publication(), job)

    assert result is JobOutcome.SUCCEEDED
    assert notifier.called_after_commit is True


@pytest.mark.asyncio
async def test_t01_source_loader_rejects_already_committed_report():
    job = _job()
    paper_id = job.business_key.rsplit(":", 1)[-1]

    class Connection:
        async def fetchrow(self, query, received_id, tenant_id, user_id, pipeline_version):
            assert str(received_id) == paper_id
            return {
                "id": received_id,
                "tenant_id": tenant_id,
                "user_id": user_id,
                "arxiv_id": "2401.12345",
                "source_revision": "v1",
                "status": "report_ready",
                "format_committed": True,
            }

    class Acquire:
        async def __aenter__(self):
            return Connection()

        async def __aexit__(self, *args):
            return None

    class Pool:
        def acquire(self):
            return Acquire()

    with pytest.raises(V2ReportAlreadyCommittedError):
        await AsyncpgV2NormalizedPaperLoader(Pool()).load(job)


@pytest.mark.asyncio
async def test_t01_handler_maps_committed_report_to_terminal(caplog):
    job = _job()
    handler = V2ReportJobHandler(lambda: None, worker_id="worker-t01")

    class Service:
        async def handle(self, received_job, context):
            del received_job, context
            raise V2ReportAlreadyCommittedError("paper already has a committed report")

    async def service():
        return Service()

    handler._get_service = service

    with caplog.at_level("WARNING"):
        result = await handler.handle(
            job,
            JobContext(
                worker_id="worker-t01",
                correlation_id=job.correlation_id,
                deadline=datetime.now(timezone.utc),
            ),
        )

    assert result.outcome is JobOutcome.FAILED
    assert result.failure_code == "REPORT_ALREADY_COMMITTED"
    assert str(job.id) in caplog.text
