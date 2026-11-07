"""E2E tabel sumber, gambar privat dan penghapusan aset laporan custom."""

from copy import deepcopy
import hashlib
from io import BytesIO
from uuid import UUID, uuid4

from PIL import Image
import pytest

from tests.e2e import seed
from tests.e2e.support_format_studio import BoundarySources, BoundaryTransport, SPECIFICATION, provider_factory
from persistence.format_studio import StudioRepository, digest
from compute_worker.service.format_studio.report_handler import CustomFormatReportJobHandler
from core_service.domain.report_pipeline_repository import get_report_pipeline_repo


class VisualSources(BoundarySources):
    """Mengganti byte jaringan gambar dengan raster fixture yang tetap divalidasi produksi."""

    def __init__(self, store):
        """Mengikat penyimpanan privat yang sama dengan acquisition laporan biasa."""
        super().__init__(store=store)
        self.store = store

    async def attach(self, reference):
        """Menyediakan tabel asli fixture dan gambar JPEG dengan hash dari byte sebenarnya."""
        source = await super().attach(reference)
        buffer = BytesIO()
        Image.new("RGB", (32, 32), (20, 90, 150)).save(buffer, format="JPEG")
        payload = buffer.getvalue()
        asset_hash = hashlib.sha256(payload).hexdigest()
        key = f"assets/{'a' * 64}/{asset_hash}"
        self.store.artifacts.put_immutable(key=key, payload=payload, content_type="image/jpeg", metadata={})
        source["visuals"] = [
            {"id": "figure1", "kind": "figure", "caption": "Original architecture", "available": True,
             "asset_path": "/" + key, "table_rows": [], "source_section_id": "s1"},
            {"id": "table1", "kind": "table", "caption": "Original measurements", "available": True,
             "asset_path": None, "table_rows": [["Metric", "Value"], ["Memory", "1.25"]], "source_section_id": "s1"},
        ]
        return source


class AssetBoundary:
    """Mengganti Supabase Storage saja untuk memeriksa manifest, signing dan cleanup."""

    def __init__(self):
        """Mencatat objek yang benar-benar melewati lifecycle upload dan penghapusan."""
        self.uploaded = []
        self.deleted = []

    async def put_assets(self, assets):
        """Memastikan byte gambar memenuhi kontrak sebelum dianggap berhasil diupload."""
        for asset in assets:
            asset.validate()
        self.uploaded.extend(assets)

    async def delete_assets(self, assets):
        """Mencatat kompensasi upload yang belum committed."""
        self.deleted.extend(asset.object_key for asset in assets)

    async def signed_read_url(self, object_key):
        """Mengembalikan tujuan signing fixture tanpa credential atau host pengguna."""
        return "https://storage.example/" + object_key

    async def delete_objects(self, object_keys):
        """Mencatat cleanup setelah endpoint delete mengotorisasi pemilik laporan."""
        self.deleted.extend(object_keys)


@pytest.mark.asyncio
async def test_table_cells_and_image_bytes_survive_custom_publication_with_private_scope(harness):
    """Dokumen mempertahankan sel sumber dan gambar hanya dapat dibaca pemilik sebelum delete."""
    tenant, user = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant, user)
    paper = (await seed.seed_papers(harness.pool, tenant, user, ("2401.00001",), status="accepted"))[0]
    repo = StudioRepository(harness.api_pool, tenant, user)
    room = await repo.create(uuid4())
    spec = deepcopy(SPECIFICATION)
    spec["sections"][0].update(figures="required", tables="required")
    room.update(specification=spec, spec_version=1, runs={"fixture": {"status": "ready", "spec_version": 1}})
    room["summary"] = {"spec_hash": digest(spec), "summary_hash": digest("visual approval"), "spec_version": 1}
    await repo.publish(room, specification_hash=digest(spec), summary_hash=digest("visual approval"))
    boundary, assets = BoundaryTransport(), AssetBoundary()

    async def pool_provider():
        """Menyediakan pool worker sehingga seluruh penulisan tetap melewati role produksi."""
        return harness.worker_pool

    harness.router.register("custom_format_report", CustomFormatReportJobHandler(pool_provider,
        provider_factory=provider_factory(boundary), sources_factory=VisualSources, asset_store_factory=lambda: assets))
    get_report_pipeline_repo()._asset_gateway = assets
    headers = harness.auth_headers(user)
    request = {"request_id": str(uuid4()), "paper_id": str(paper), "format_id": room["id"], "revision": 1}
    submitted = await harness.core.post("/v1/custom-reports", json=request, headers=headers)
    assert submitted.status_code == 202, submitted.text
    await harness.drain()
    assert len(assets.uploaded) == 1
    asset = assets.uploaded[0]
    document = await harness.core.get(f"/v1/reports/{asset.report_id}/document", headers=headers)
    assert document.status_code == 200, document.text
    blocks = document.json()["sections"][0]["blocks"]
    table = next(block for block in blocks if block["type"] == "table")
    figure = next(block for block in blocks if block["type"] == "figure")
    assert table["rows"] == [["Metric", "Value"], ["Memory", "1.25"]]
    assert figure["asset_path"] == f"/v1/reports/{asset.report_id}/assets/{asset.asset_id}"
    signed = await harness.core.get(figure["asset_path"], headers=headers)
    assert signed.status_code == 307 and asset.object_key in signed.headers["location"]
    foreign_tenant, foreign_user = seed.new_scope()
    await seed.seed_scope(harness.pool, foreign_tenant, foreign_user)
    assert (await harness.core.get(figure["asset_path"], headers=harness.auth_headers(foreign_user))).status_code == 404
    assert (await harness.core.delete(f"/v1/reports/{asset.report_id}", headers=headers)).status_code == 204
    assert asset.object_key in assets.deleted
    assert (await harness.core.get(figure["asset_path"], headers=headers)).status_code == 404
