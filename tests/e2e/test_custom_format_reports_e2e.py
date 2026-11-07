"""E2E generasi laporan custom, identitas revisi, Library dan kebijakan kegagalan provider."""

from copy import deepcopy
from uuid import UUID, uuid4

import pytest

from tests.e2e import seed
from tests.e2e.support_format_studio import SPECIFICATION, BoundaryTransport, BoundarySources, provider_factory
from persistence.format_studio import StudioRepository, digest
from compute_worker.service.format_studio.report_handler import CustomFormatReportJobHandler


async def prepare(harness, *, fail_write_once=False):
    """Menyiapkan format terbit fixture; alur chat sampai publish diuji di file E2E Studio."""
    tenant, user = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant, user)
    papers = await seed.seed_papers(harness.pool, tenant, user, ("2401.00001",), status="accepted")
    boundary = BoundaryTransport(fail_write_once=fail_write_once)

    async def pool_provider():
        """Menyediakan pool worker dengan role produksi pada harness."""
        return harness.worker_pool

    harness.router.register("custom_format_report", CustomFormatReportJobHandler(pool_provider,
        provider_factory=provider_factory(boundary), sources_factory=lambda store: BoundarySources(store=store)))
    identifier = await publish_fixture(harness, tenant, user)
    return tenant, user, papers[0], identifier, boundary


async def publish_fixture(harness, tenant, user, *, name="Method brief"):
    """Menyemai hanya definisi format, bukan laporan hasil atau keputusan worker."""
    repo = StudioRepository(harness.api_pool, tenant, user)
    room = await repo.create(uuid4())
    spec = deepcopy(SPECIFICATION) | {"name": name}
    room.update(specification=spec, spec_version=1, runs={"fixture": {"status": "ready", "spec_version": 1}})
    room["summary"] = {"spec_hash": digest(spec), "summary_hash": digest("approved fixture"), "spec_version": 1}
    await repo.publish(room, specification_hash=digest(spec), summary_hash=digest("approved fixture"))
    return room["id"]


async def submit(harness, user, paper, identifier, *, request_id=None):
    """Menggunakan endpoint custom biasa dengan revisi terkunci dan idempotency eksplisit."""
    body = {"request_id": request_id or str(uuid4()), "paper_id": str(paper), "format_id": identifier, "revision": 1}
    return await harness.core.post("/v1/custom-reports", json=body, headers=harness.auth_headers(user))


@pytest.mark.asyncio
async def test_custom_report_commits_reads_groups_filters_and_preserves_revision_after_archive(harness):
    """Hasil tersimpan sebagai laporan biasa dan dua format custom tidak saling menduplikasi."""
    tenant, user, paper, identifier, boundary = await prepare(harness)
    request_id = str(uuid4())
    first = await submit(harness, user, paper, identifier, request_id=request_id)
    replay = await submit(harness, user, paper, identifier, request_id=request_id)
    assert first.status_code == replay.status_code == 202, first.text
    assert first.json()["job_id"] == replay.json()["job_id"]
    await harness.drain()
    headers = harness.auth_headers(user)
    status = await harness.core.get(f"/v1/reports/jobs/{first.json()['job_id']}", headers=headers)
    assert status.status_code == 200, status.text
    assert status.json()["status"] == "succeeded", status.text
    report_id = status.json()["report_id"]
    read = await harness.core.get(f"/v1/reports/{report_id}", headers=headers)
    assert read.status_code == 200 and read.json()["format_id"] == identifier, read.text
    assert read.json()["format_label"] == "Method brief"
    # Pergantian nama katalog tidak mengubah nama snapshot revisi yang telah dipakai laporan.
    await harness.pool.execute("UPDATE report_formats SET name='Renamed catalog' WHERE id=$1", UUID(identifier))
    pinned = await harness.core.get(f"/v1/reports/{report_id}", headers=headers)
    assert pinned.json()["format_label"] == "Method brief"
    revision = await harness.core.get(f"/v1/report-formats/{identifier}/revisions/1", headers=headers)
    assert revision.json()["name"] == "Method brief"
    document = await harness.core.get(f"/v1/reports/{report_id}/document", headers=headers)
    assert document.status_code == 200 and document.json()["schema_version"] == "report-document@1.0", document.text
    assert document.json()["format_key"] == identifier
    duplicate = await submit(harness, user, paper, identifier)
    assert duplicate.status_code == 409
    second_id = await publish_fixture(harness, tenant, user, name="Another brief")
    second = await harness.core.post("/v1/reports/generate",
        json={"paper_id": str(paper), "format_id": second_id, "format_revision": 1},
        headers=harness.auth_headers(user, idempotency_key="custom-standard-generate-0001"))
    assert second.status_code == 202, second.text
    await harness.drain()
    formats = await harness.core.get(f"/v1/papers/{paper}/report-formats", headers=headers)
    assert len(formats.json()["items"]) == 2, formats.text
    assert {item["format_id"] for item in formats.json()["items"]} == {identifier, second_id}
    grouped = await harness.core.get("/v1/reports?group_by_paper=true", headers=headers)
    assert len(grouped.json()["items"]) == 1, grouped.text
    filtered = await harness.core.get(f"/v1/reports?format_id={identifier}", headers=headers)
    assert len(filtered.json()["items"]) == 1 and filtered.json()["items"][0]["id"] == report_id, filtered.text
    assert (await harness.core.delete(f"/v1/report-formats/{identifier}", headers=headers)).status_code == 204
    assert (await harness.core.get(f"/v1/reports/{report_id}/document", headers=headers)).status_code == 200
    notifications = await harness.pool.fetchval("SELECT count(*) FROM notifications WHERE tenant_id=$1 AND user_id=$2 AND event_type='report_complete'", tenant, user)
    assert notifications == 2
    assert (await harness.core.delete(f"/v1/reports/{report_id}", headers=headers)).status_code == 204
    assert (await harness.core.get(f"/v1/reports/{report_id}/document", headers=headers)).status_code == 404


@pytest.mark.asyncio
async def test_custom_report_provider_exhaustion_cancels_and_new_attempt_replans(harness):
    """Kuota laporan biasa tidak meninggalkan hasil parsial dan retry mulai rencana baru."""
    tenant, user, paper, identifier, boundary = await prepare(harness, fail_write_once=True)
    first = await submit(harness, user, paper, identifier)
    assert first.status_code == 202, first.text
    await harness.drain()
    row = await harness.pool.fetchrow("SELECT status::text FROM job_queue WHERE job_id=$1", UUID(first.json()["job_id"]))
    assert row["status"] == "failed"
    assert await harness.pool.fetchval("SELECT count(*) FROM reports WHERE paper_id=$1", paper) == 0
    plans = boundary.calls.count("format-studio-plan@1.0")
    second = await submit(harness, user, paper, identifier)
    assert second.status_code == 202, second.text
    await harness.drain()
    assert boundary.calls.count("format-studio-plan@1.0") == plans + 1
    assert await harness.pool.fetchval("SELECT count(*) FROM reports WHERE paper_id=$1", paper) == 1


@pytest.mark.asyncio
async def test_custom_report_respects_owner_and_shared_report_quota(harness, monkeypatch):
    """Format asing ditolak dan Studio tidak menjadi jalan memintas admission laporan harian."""
    tenant, user, paper, identifier, _ = await prepare(harness)
    foreign_tenant, foreign_user = seed.new_scope()
    await seed.seed_scope(harness.pool, foreign_tenant, foreign_user)
    forbidden = await submit(harness, foreign_user, paper, identifier)
    assert forbidden.status_code == 404
    monkeypatch.setenv("REPORT_DAILY_QUOTA", "1")
    first = await submit(harness, user, paper, identifier)
    assert first.status_code == 202, first.text
    await harness.drain()
    second_id = await publish_fixture(harness, tenant, user, name="Second brief")
    denied = await submit(harness, user, paper, second_id)
    assert denied.status_code == 429, denied.text
    assert await harness.pool.fetchval("SELECT count(*) FROM report_admissions WHERE tenant_id=$1 AND user_id=$2", tenant, user) == 1
