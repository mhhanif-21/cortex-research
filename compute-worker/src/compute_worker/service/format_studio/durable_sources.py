"""Mengikat sumber Studio dan gambar privat ke checkpoint yang dapat dipindahkan worker."""

from uuid import UUID, uuid5
from contracts.arxiv import parse_arxiv_reference
from compute_worker.service.v2_report_models import PrivateReportAsset
from .sources import StudioSources


class DurableStudioSources:
    """Menggunakan acquisition existing dan Supabase privat tanpa menyimpan path container."""

    def __init__(self, local_sources, room: dict, tenant_id: UUID, user_id: UUID, asset_store, *, attempt_key: str):
        """Mengikat cache per room dan batas upload aset produksi yang sudah tersedia."""
        self.local = local_sources
        self.room = room
        self.tenant = tenant_id
        self.user = user_id
        self.asset_store = asset_store
        self.attempt_key = attempt_key
        self.uploaded = []

    def load(self, identifier: str) -> dict:
        """Membaca snapshot sumber yang sudah lengkap dari checkpoint PostgreSQL."""
        return self.room["sources"][identifier]

    def context(self, source: dict) -> dict:
        """Memakai penyusun konteks yang sama dengan pilot nyata."""
        return StudioSources.context(self.local, source)

    def chat_summary(self, source: dict) -> dict:
        """Memakai ringkasan metadata yang sama dengan sumber lokal."""
        return StudioSources.chat_summary(self.local, source)

    async def attach(self, reference: str) -> dict:
        """Mematerialisasi gambar sekali dan menyimpan manifest berbasis hash ke state room."""
        parsed = parse_arxiv_reference(reference)
        for identifier, source in self.room.setdefault("sources", {}).items():
            if identifier == parsed.identifier + (parsed.revision or ""):
                return source
        source = await self.local.attach(reference)
        assets = []
        room_id = UUID(self.room["id"])
        for visual in source["visuals"]:
            if visual["kind"] != "figure" or not visual["available"]:
                continue
            path = visual["asset_path"]
            payload = self.local.store.artifacts.read("private://" + path.lstrip("/"))
            content_hash = "sha256:" + path.rsplit("/", 1)[-1]
            asset_id = uuid5(room_id, f"studio-source:{self.attempt_key}:{visual['id']}:{content_hash}")
            asset = PrivateReportAsset(asset_id=asset_id, report_id=room_id, tenant_id=self.tenant,
                user_id=self.user, visual_id=visual["id"], source_hash=source["source_hash"],
                content_hash=content_hash, content_type="image/jpeg", payload=payload)
            asset.validate()
            assets.append(asset)
            visual.update(asset_path=f"/v1/format-studio/rooms/{room_id}/assets/{asset_id}",
                          asset_id=str(asset_id), object_key=asset.object_key,
                          content_hash=content_hash, content_type=asset.content_type, content_length=len(payload))
        if assets:
            self.uploaded.extend(assets)
            await self.asset_store.put_assets(tuple(assets))
        self.room["sources"][source["id"]] = source
        return source

    async def reconcile_uploads(self, saved_room: dict) -> None:
        """Menghapus hanya upload attempt ini yang tidak memiliki manifest room committed."""
        committed = {visual["object_key"] for source in saved_room.get("sources", {}).values()
                     for visual in source["visuals"] if visual.get("object_key")}
        orphaned = tuple(asset for asset in self.uploaded if asset.object_key not in committed)
        if orphaned:
            await self.asset_store.delete_assets(orphaned)
