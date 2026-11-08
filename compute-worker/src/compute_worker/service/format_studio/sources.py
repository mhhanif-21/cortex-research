"""Acquisition contoh arXiv dan aset nyata tanpa mengubah status paper produksi."""

import asyncio
import json
import re

from contracts.arxiv import parse_arxiv_reference, ArxivLiveMetadataAdapter
from compute_worker.integration.arxiv_html_acquirer import ArxivFullTextHtmlAcquirer
from compute_worker.integration.v2_asset_materializer import ControlledAssetMaterializer
from compute_worker.service.html_paper_normalizer import HtmlPaperNormalizer
from compute_worker.service.format_studio.storage import StudioStore
from compute_worker.service.format_studio.quality import evidence_catalog

CONTEXT_BUDGET = 120_000
# Bagian periferal dibuang paling awal, lampiran hanya jika anggaran masih terlampaui.
PERIPHERAL_HEADING = re.compile(
    r"^\s*(?:\d+(?:\.\d+)*\.?\s+)?(?:references?|bibliography|acknowledg(?:e)?ments?|author contributions?|funding)\s*$", re.I)
APPENDIX_HEADING = re.compile(r"^\s*(?:appendix|appendices|supplementary)\b", re.I)


class SourceContextLimitError(ValueError):
    """Sumber terlalu panjang untuk batas konteks yang didukung tanpa pemotongan diam-diam."""


def fit_sections(sections: list[dict], budget: int) -> tuple[list[dict], list[dict]]:
    """Membuang bagian periferal lalu lampiran dari belakang sampai muat; bagian inti tidak pernah dipotong."""
    total = sum(len(section["text"]) for section in sections)
    omitted: set[str] = set()
    for pattern in (PERIPHERAL_HEADING, APPENDIX_HEADING):
        for section in reversed(sections):
            if total <= budget:
                break
            if pattern.match(section["heading"]) and section["id"] not in omitted:
                omitted.add(section["id"])
                total -= len(section["text"])
    if total > budget:
        raise SourceContextLimitError("Source exceeds the supported context budget")
    return ([section for section in sections if section["id"] not in omitted],
            [section for section in sections if section["id"] in omitted])


def summarize_source(source: dict) -> dict:
    """Menghitung metadata ringan sumber: judul, heading bagian serta jumlah gambar dan tabel yang tersedia."""
    available = [visual for visual in source["visuals"] if visual["available"]]
    return {"id": source["id"], "title": source["title"],
            "section_headings": [section["heading"] for section in source["sections"]],
            "available_figures": sum(1 for visual in available if visual["kind"] == "figure"),
            "available_tables": sum(1 for visual in available if visual["kind"] == "table")}


class StudioSources:
    """Memakai acquisition, normalizer dan materializer aset yang dipakai produksi."""

    def __init__(self, store: StudioStore, *, acquirer=None, metadata=None):
        """Mengikat cache sumber publik dengan batas arXiv existing."""
        self.store = store
        self.acquirer = acquirer or ArxivFullTextHtmlAcquirer()
        self.metadata = metadata or ArxivLiveMetadataAdapter()

    async def attach(self, value: str) -> dict:
        """Mengambil sumber penuh satu revisi lalu mencatat visual yang berhasil diunduh."""
        reference = parse_arxiv_reference(value)
        if reference.revision is None:
            resolved = await self.metadata.resolve(reference)
            reference = parse_arxiv_reference(reference.identifier + resolved.revision)
        identifier = reference.identifier + (reference.revision or "")
        cached = self.store.root / "sources" / f"{identifier}.json"
        if cached.is_file():
            return json.loads(cached.read_bytes())
        acquired = await self.acquirer.acquire(identifier)
        paper = await asyncio.to_thread(HtmlPaperNormalizer().normalize, acquired)
        materializer = ControlledAssetMaterializer(self.store.artifacts)
        controlled = await materializer.materialize(paper)
        visuals = []
        for visual in paper.visual_manifest:
            path = controlled.get(visual.visual_id)
            visuals.append({
                "id": visual.visual_id, "kind": visual.kind, "caption": visual.caption,
                "source_section_id": visual.source_section_id,
                "table_rows": [list(row) for row in visual.table_rows],
                "asset_path": path, "available": bool(path) if visual.kind == "figure" else bool(visual.table_rows),
            })
        source = {
            "id": paper.paper_identifier, "title": paper.title, "source_url": paper.source_url,
            "source_hash": paper.source_hash,
            "sections": [{"id": section.section_id, "heading": section.heading,
                          "text": section.direct_text} for section in paper.reportable_outline if section.direct_text],
            "visuals": visuals,
        }
        self.store.artifacts.put_immutable(
            key=f"sources/{identifier}.json", payload=json.dumps(source, ensure_ascii=False).encode(),
            content_type="application/json", metadata={"source_hash": paper.source_hash},
        )
        return source

    def load(self, identifier: str) -> dict:
        """Membaca hanya referensi arXiv valid yang sebelumnya diambil."""
        reference = parse_arxiv_reference(identifier)
        canonical = reference.identifier + (reference.revision or "")
        return json.loads(self.store.artifacts.read(f"private://sources/{canonical}.json"))

    def context(self, source: dict, *, budget=CONTEXT_BUDGET) -> dict:
        """Memadatkan sumber dengan membuang bagian periferal lebih dulu, tanpa memotong isi bagian inti."""
        kept, omitted = fit_sections(source["sections"], budget)
        trimmed = dict(source, sections=kept)
        return {"id": source["id"], "title": source["title"],
                "outline": [{"id": section["id"], "heading": section["heading"]} for section in kept],
                "evidence_catalog": list(evidence_catalog(trimmed).values()),
                "visuals": [visual for visual in source["visuals"] if visual["available"]],
                "unavailable_visuals": [{"id": visual["id"], "kind": visual["kind"], "caption": visual["caption"]}
                                        for visual in source["visuals"] if not visual["available"]],
                "source_complete": not omitted,
                "omitted_sections": [{"id": section["id"], "heading": section["heading"]} for section in omitted]}

    def chat_summary(self, source: dict) -> dict:
        """Meringkas metadata sumber untuk memori chat tanpa menyertakan teks mentah paper."""
        return summarize_source(source)

