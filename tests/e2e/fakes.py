"""Batas eksternal palsu untuk harness E2E: arXiv, Gemini, PDF, dan metadata.

Semua logika internal Cortex (state machine, transaksi, persistensi) tetap nyata;
hanya I/O jaringan di luar sistem yang digantikan objek deterministik ini.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Mapping

from contracts.arxiv import ArxivMetadata, ArxivNotFoundError, ArxivReference
from compute_worker.domain.arxiv import RawCandidate, SearchOutput
from compute_worker.domain.inactivity_generation import (
    InactivitySelectionDecision,
    InactivitySelectionOutput,
)
from compute_worker.domain.translation import TranslationBatchItem, TranslationBatchResult
from compute_worker.integration.arxiv_pdf_visual_extractor import PdfVisualError
from compute_worker.service.gemini_stage_fallback import GeminiStageResponse
from compute_worker.service.html_paper_normalizer import (
    NormalizedPaper,
    SourcePosition,
    SourceSection,
)


def _response(payload: Mapping[str, Any]) -> GeminiStageResponse:
    return GeminiStageResponse(status_code=200, body=json.dumps(payload))


def _section(section_id: str, heading: str, order: int, text: str) -> SourceSection:
    return SourceSection(
        section_id=section_id,
        heading=heading,
        source_heading_level=2,
        heading_level=2,
        parent_section_id=None,
        source_order=order,
        direct_text=text,
        kind="content_section",
        excluded_reason=None,
        source_position=SourcePosition(line=order, column=0),
    )


def normalized_paper(identifier: str) -> NormalizedPaper:
    """Membangun sumber ternormalisasi tanpa figur agar tidak butuh asset store."""

    abstract = _section("S1", "Abstract", 1, "The original abstract text.")
    method = _section("S2", "2 Method", 2, "The source explains the bounded method.")
    return NormalizedPaper(
        schema_id="normalized-paper",
        schema_version="2.0",
        pipeline_version="html_single_paper_v2",
        paper_identifier=identifier,
        title="Original English Paper Title",
        source_mode="native_arxiv_html",
        source_url=f"https://arxiv.org/html/{identifier}",
        source_hash="sha256:" + "a" * 64,
        source_outline=(abstract, method),
        reportable_outline=(abstract, method),
        visual_manifest=(),
        all_visuals=(),
        formulas=(),
        excluded_section_ids=(),
        source_text="The original abstract text. The source explains the bounded method.",
    )


class FakeHtmlAcquirer:
    """Acquirer HTML deterministik yang mengembalikan identifier apa adanya."""

    async def acquire(self, identifier: str) -> str:
        return identifier


class FakeNormalizer:
    """Normalizer yang memetakan identifier menjadi NormalizedPaper tanpa parsing."""

    def normalize(self, acquired: str) -> NormalizedPaper:
        return normalized_paper(acquired)


class FakePdfAcquirer:
    """PDF acquirer yang selalu menandakan sumber PDF tidak tersedia."""

    async def acquire(self, identifier: str) -> str:
        raise PdfVisualError("no original pdf in the deterministic harness")


class FakeStageTransport:
    """Transport Gemini stage-aware yang menyajikan keluaran sah dan deterministik.

    Mode ``fail_all`` mensimulasikan seluruh model fallback gagal sehingga pipeline
    berakhir retryable tanpa memanggil jaringan.
    """

    def __init__(self, *, fail_all: bool = False) -> None:
        self.fail_all = fail_all
        self.calls: list[str] = []

    async def __call__(
        self,
        model: str,
        payload: Mapping[str, Any],
        timeout_seconds: float,
    ) -> GeminiStageResponse:
        del model, timeout_seconds
        stage = str(payload.get("stage"))
        self.calls.append(stage)
        if self.fail_all:
            return GeminiStageResponse(status_code=503, body=json.dumps({"error": "unavailable"}))
        if stage == "1a_content_plan":
            return _response(
                {
                    "schema_id": "research-content-plan",
                    "schema_version": "2.0",
                    "key_findings": [
                        {
                            "finding_id": "finding-abstract",
                            "source_section_ids": ["S1"],
                            "evidence_refs": ["source:S1"],
                            "summary": "Source abstract scope.",
                        },
                        {
                            "finding_id": "finding-method",
                            "source_section_ids": ["S2"],
                            "evidence_refs": ["source:S2"],
                            "summary": "Source method is bounded.",
                        },
                    ],
                    "visual_plan": [],
                }
            )
        if stage == "1b_structure_plan":
            return _response(
                {
                    "schema_id": "research-structure-plan",
                    "schema_version": "2.0",
                    "report_sections": [
                        {
                            "source_section_id": "S1",
                            "heading": "Abstract",
                            "heading_level": 2,
                            "section_kind": "content_section",
                            "purpose_id": "abstract_summary",
                            "key_point_ids": ["finding-abstract"],
                        },
                        {
                            "source_section_id": "S2",
                            "heading": "2 Method",
                            "heading_level": 2,
                            "section_kind": "content_section",
                            "purpose_id": "method_summary",
                            "key_point_ids": ["finding-method"],
                        },
                    ],
                }
            )
        if stage in {"3_write", "4b_repair"}:
            return _response(
                {
                    "schema_id": "report-section-bodies",
                    "schema_version": "2.0",
                    "section_bodies": [
                        {
                            "source_section_id": "S1",
                            "prose_indonesian": "Bagian ini merangkum ruang lingkup penelitian dari abstrak sumber.",
                            "evidence_refs": ["source:S1"],
                        },
                        {
                            "source_section_id": "S2",
                            "prose_indonesian": "Metode ini membatasi proses berdasarkan bukti sumber.",
                            "evidence_refs": ["source:S2"],
                        },
                    ],
                }
            )
        if stage == "4_evaluate":
            untrusted = payload.get("untrusted_input")
            materialized_hash = ""
            if isinstance(untrusted, Mapping):
                materialized_hash = str(untrusted.get("materialized_hash", ""))
            return _response(
                {
                    "schema_id": "research-report-quality",
                    "schema_version": "2.0",
                    "passed": True,
                    "deterministic_findings": [],
                    "evaluator_findings": [],
                    "materialized_hash": materialized_hash,
                }
            )
        if stage == "5_signal":
            return _response(
                {
                    "schema_id": "research-compressed-signal",
                    "schema_version": "2.0",
                    "data": {
                        "main_topic": "Bounded report generation",
                        "problem_addressed": "Unsafe report structure",
                        "approach": "Deterministic materialization",
                        "results": "Source hierarchy stays intact",
                        "remaining_gap": None,
                    },
                    "evidence_refs": ["source:S1", "source:S2"],
                }
            )
        if stage == "format_outline":
            return _response(
                {
                    "paragraphs": [
                        {"heading": f"Bagian {index}", "key_points": ["satu", "dua", "tiga"]}
                        for index in range(1, 6)
                    ]
                }
            )
        if stage == "format_prose":
            return _response(
                {
                    "paragraphs": [
                        {
                            "label": label,
                            "text": "Bagian ini adalah ringkasan yang berasal dari sumber asli dan ditulis untuk pembaca.",
                        }
                        for label in (
                            "Masalah",
                            "Teori dan rancangan",
                            "Metode",
                            "Eksperimen dan hasil",
                            "Analisis dan kesimpulan",
                        )
                    ]
                }
            )
        if stage == "format_aspect_lines":
            aspects = (
                "Latar", "Masalah", "Celah pada riset sebelumnya", "Teori atau dasar",
                "Kontribusi", "Komponen metode", "Alur metode", "Aturan keputusan", "Biaya",
                "Data", "Model dan pengaturan", "Baseline", "Metrik", "Hasil utama",
                "Tren atau alasan hasil", "Ablasi atau eksperimen tambahan", "Contoh kerja",
                "Kesimpulan", "Batas dan pekerjaan lanjutan (menurut penulis)",
            )
            return _response({"lines": [f"{aspect} | Isi dari sumber asli" for aspect in aspects]})
        if stage == "format_note":
            return _response({"note": "[MY NOTE] sampel kecil"})
        if stage == "format_number_rows":
            return _response(
                {
                    "rows": [
                        {
                            "context": "main-results",
                            "item": "ringkasan",
                            "value": "NOT STATED",
                            "where": "Abstract",
                        }
                    ]
                }
            )
        if stage == "format_number_sections":
            headings = (
                "1. Spesifikasi data", "2. Pengaturan", "3. Hasil utama",
                "4. Ablasi", "5. Satu tahap vs dua tahap", "6. Eksperimen tambahan",
            )
            return _response(
                {
                    "sections": [
                        {"heading": heading, "headers": ["Ringkasan"], "rows": [["NOT STATED"]]}
                        for heading in headings
                    ]
                }
            )
        if stage == "format_number_rules":
            return _response({"rules": ["Tidak ada aturan angka yang dinyatakan."]})
        if stage == "format_review_claims":
            return _response(
                {
                    "claims": [
                        {
                            "claim": "Penulis mengusulkan metode baru",
                            "evidence": "Abstrak sumber",
                            "explanation": "NOT STATED",
                        }
                    ]
                }
            )
        if stage == "format_review_answers":
            return _response(
                {
                    "answers": [
                        {
                            "claim_index": 1,
                            "r1": "NOT STATED",
                            "r2": "NOT STATED",
                            "r3": "NOT STATED",
                            "r4": "NOT STATED",
                            "r5": "NOT STATED",
                            "r6": "N/A",
                            "reason": "R1: NOT STATED; R2: NOT STATED",
                        }
                    ]
                }
            )
        if stage == "format_review_sections":
            return _response(
                {
                    "author_limits": ["Batas tidak dinyatakan oleh penulis"],
                    "reader_notes": ["[MY NOTE] R2: NOT STATED; hanya satu klaim"],
                    "open_questions": ["Apakah ada uji lain?"],
                    "verdict": "[MY NOTE] Bukti terbatas. [MY NOTE] Perlu replikasi. [MY NOTE] Arah jelas.",
                }
            )
        if stage == "format_verify":
            return _response({"issues": ["NONE"], "fixed_output": "x"})
        raise AssertionError(f"unexpected stage: {stage}")


class FakeTranslator:
    """Translator deterministik yang mengembalikan abstrak Indonesia tersimulasi."""

    max_characters = 20000
    max_requests = 2

    async def translate_batch(self, items: list[TranslationBatchItem]) -> TranslationBatchResult:
        translated = [
            item.model_copy(
                update={
                    "abstract_id": f"[id] {item.abstract_en}",
                    "status": "azure_translate",
                    "character_count": len(item.abstract_en),
                }
            )
            for item in items
        ]
        return TranslationBatchResult(
            items=translated,
            translator_version="fake-translator-v1",
            request_count=1,
            retry_count=0,
            total_character_count=sum(len(item.abstract_en) for item in items),
        )


class FakeArxivDiscoveryAdapter:
    """ArxivPort deterministik untuk daily fetch tanpa jaringan."""

    def __init__(self, *, candidates_per_search: int = 2) -> None:
        self.candidates_per_search = candidates_per_search

    async def search_arxiv(self, request) -> SearchOutput:
        now = datetime.now(timezone.utc)
        candidates = [
            RawCandidate(
                arxiv_id=f"2601.{index:05d}",
                revision="v1",
                title=f"Daily paper {index}",
                abstract=f"Deterministic abstract {index}",
                published_at=now,
                source_url=f"https://arxiv.org/abs/2601.{index:05d}",
                search_rank=index + 1,
                authors=["Cortex Tester"],
                categories=[],
            )
            for index in range(self.candidates_per_search)
        ]
        return SearchOutput(candidates=candidates, query_hash=request.query_hash, fetched_at=now)

    async def fetch_arxiv(self, request):
        raise NotImplementedError("daily discovery never fetches source artifacts")


class FakeDailyRanker:
    """DailyRankingPort deterministik yang mempertahankan urutan kandidat."""

    async def rank(self, *, job, research_goal, candidates) -> tuple[str, ...]:
        del job, research_goal
        return tuple(candidate.canonical_id for candidate in candidates)


class FakeScorer:
    """Pengganti PersonalizationScoringService yang tidak menyentuh storage privat."""


class FakeInactivitySelector:
    """InactivitySelector deterministik yang memilih sejumlah kandidat teratas."""

    def __init__(self, *, select_count: int | None = None) -> None:
        self.select_count = select_count

    async def select(
        self,
        *,
        job,
        research_goal,
        signals,
        candidates,
        min_reports,
        max_reports,
    ):
        del job, research_goal, signals
        target = self.select_count if self.select_count is not None else max_reports
        count = min(target, len(candidates))
        lower_bound = min(min_reports, len(candidates))
        count = max(count, lower_bound)
        decisions = tuple(
            InactivitySelectionDecision(
                paper_id=candidate.paper_id,
                selected=index < count,
                rationale=f"Selected rank {index + 1}" if index < count else "Returned to pool",
            )
            for index, candidate in enumerate(candidates)
        )
        return InactivitySelectionOutput(decisions=decisions)


class FakeArxivMetadataAdapter:
    """Adapter metadata arXiv deterministik pengganti ArxivLiveMetadataAdapter."""

    def __init__(
        self,
        *,
        withdrawn: bool = False,
        not_found: bool = False,
        has_html: bool = True,
        search_results: int = 3,
    ) -> None:
        self.withdrawn = withdrawn
        self.not_found = not_found
        self.has_html = has_html
        self.search_results = search_results

    async def search_by_category(self, category: str, max_results: int = 30) -> list[ArxivMetadata]:
        count = min(self.search_results, max_results)
        return [
            ArxivMetadata(
                identifier=f"2601.{index:05d}",
                revision="v1",
                title=f"Synthetic {category} paper {index}",
                abstract_en="A deterministic abstract for custom search coverage.",
                authors=["Cortex Tester"],
                published_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
                withdrawn=False,
            )
            for index in range(count)
        ]

    async def resolve(self, reference: ArxivReference) -> ArxivMetadata:
        if self.not_found:
            raise ArxivNotFoundError("arxiv paper not found")
        return ArxivMetadata(
            identifier=reference.identifier,
            revision=reference.revision or "v1",
            title=f"Synthetic paper {reference.identifier}",
            abstract_en="A deterministic abstract for end-to-end coverage.",
            authors=["Cortex Tester"],
            published_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
            withdrawn=self.withdrawn,
        )

    async def check_html_availability(
        self, identifier: str, revision: str | None = None
    ) -> tuple[bool, str | None]:
        del identifier, revision
        return self.has_html, "native_arxiv_html"


__all__ = [
    "FakeArxivDiscoveryAdapter",
    "FakeArxivMetadataAdapter",
    "FakeDailyRanker",
    "FakeHtmlAcquirer",
    "FakeInactivitySelector",
    "FakeNormalizer",
    "FakePdfAcquirer",
    "FakeScorer",
    "FakeStageTransport",
    "FakeTranslator",
    "normalized_paper",
]
