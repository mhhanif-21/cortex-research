"""Golden and graph tests for the isolated HTML single-paper report pipeline."""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Mapping

import pytest

from contracts.report_pipeline_v2 import (
    ContentPlanOutput,
    SectionBodiesOutput,
    StructurePlanOutput,
)
from compute_worker.domain.html_pipeline_prompt_registry import HtmlPipelinePromptRegistry
from compute_worker.service.gemini_stage_fallback import (
    GeminiStageFallbackClient,
    GeminiStageResponse,
    ProviderRequestBudget,
)
from compute_worker.service.html_paper_normalizer import (
    AssetReference,
    NormalizedPaper,
    SourcePosition,
    SourceSection,
    VisualRecord,
)
from compute_worker.service.html_report_pipeline import (
    HtmlSinglePaperReportGraph,
    PIPELINE_V2_STAGES,
)
from compute_worker.service.report_materializer import (
    HtmlReportMaterializer,
    ReportMaterializationError,
)
from compute_worker.service.report_quality_v2 import V2DeterministicQualityGate
from compute_worker.service.safe_report_renderer import (
    ReportRenderError,
    SafeReportHtmlRenderer,
)


def _paper() -> NormalizedPaper:
    abstract = SourceSection(
        section_id="S1",
        heading="Abstract",
        source_heading_level=3,
        heading_level=2,
        parent_section_id=None,
        source_order=1,
        direct_text="The original abstract text.",
        kind="content_section",
        excluded_reason=None,
        source_position=SourcePosition(line=3, column=0),
    )
    method = SourceSection(
        section_id="S2",
        heading="2 Method",
        source_heading_level=2,
        heading_level=2,
        parent_section_id=None,
        source_order=2,
        direct_text="The source explains the bounded method.",
        kind="content_section",
        excluded_reason=None,
        source_position=SourcePosition(line=7, column=0),
    )
    references = SourceSection(
        section_id="S3",
        heading="References",
        source_heading_level=2,
        heading_level=2,
        parent_section_id=None,
        source_order=3,
        direct_text="[1] Source citation.",
        kind="content_section",
        excluded_reason="references",
        source_position=SourcePosition(line=12, column=0),
    )
    visual = VisualRecord(
        visual_id="FIG.S2.F1",
        kind="figure",
        source_section_id="S2",
        source_order=1,
        caption="Figure 1: Original English source caption.",
        assets=(
            AssetReference(
                source_path="fig1.png",
                asset_url="https://arxiv.org/html/2401.12345v1/fig1.png",
                status="approved",
            ),
        ),
        table_rows=(),
        has_inline_svg=False,
        source_position=SourcePosition(line=9, column=0),
    )
    return NormalizedPaper(
        schema_id="normalized-paper",
        schema_version="2.0",
        pipeline_version="html_single_paper_v2",
        paper_identifier="2401.12345v1",
        title="Original English Paper Title",
        source_mode="native_arxiv_html",
        source_url="https://arxiv.org/html/2401.12345v1",
        source_hash="sha256:" + "a" * 64,
        source_outline=(abstract, method, references),
        reportable_outline=(abstract, method),
        visual_manifest=(visual,),
        all_visuals=(visual,),
        formulas=(),
        excluded_section_ids=("S3",),
        source_text="The original abstract text. The source explains the bounded method.",
    )


def _content_plan() -> ContentPlanOutput:
    return ContentPlanOutput(
        key_findings=[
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
        visual_plan=[
            {
                "visual_id": "FIG.S2.F1",
                "reason": "Explains the method flow.",
                "evidence_refs": ["source:S2"],
            }
        ],
    )


def _structure_plan() -> StructurePlanOutput:
    return StructurePlanOutput(
        report_sections=[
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
                "visual_placements": [
                    {
                        "visual_id": "FIG.S2.F1",
                        "placement_intent": "after the method explanation",
                        "needs_interpretation": True,
                    }
                ],
            },
        ]
    )


def _section_bodies(*, unsafe_prose: bool = False) -> SectionBodiesOutput:
    method_prose = (
        "Metode ini <script>alert(1)</script> membatasi proses berdasarkan bukti sumber dengan formula \\(alpha\\)."
        if unsafe_prose
        else "Metode ini membatasi proses berdasarkan bukti sumber."
    )
    return SectionBodiesOutput(
        section_bodies=[
            {
                "source_section_id": "S1",
                "prose_indonesian": "Bagian ini merangkum ruang lingkup penelitian dari abstrak sumber.",
                "evidence_refs": ["source:S1"],
            },
            {
                "source_section_id": "S2",
                "prose_indonesian": method_prose,
                "visual_leads": [
                    {
                        "visual_id": "FIG.S2.F1",
                        "lead_indonesian": "Gambar berikut menjelaskan alur metode yang diuji.",
                        "evidence_refs": ["source:S2"],
                    }
                ],
                "evidence_refs": ["source:S2"],
            },
        ]
    )


def _materialized():
    return HtmlReportMaterializer().materialize(
        paper=_paper(),
        content_plan=_content_plan(),
        structure_plan=_structure_plan(),
        section_bodies=_section_bodies(),
    )


def test_materializer_emits_exact_source_hierarchy_and_deterministic_marker() -> None:
    report = _materialized()

    assert report.markdown_content == (
        "# Original English Paper Title\n\n"
        "## Abstract\n\n"
        "Bagian ini merangkum ruang lingkup penelitian dari abstrak sumber.\n\n"
        "## 2 Method\n\n"
        "Metode ini membatasi proses berdasarkan bukti sumber.\n\n"
        "Gambar berikut menjelaskan alur metode yang diuji.\n"
        "<!-- cortex-visual:FIG.S2.F1 -->\n"
    )
    assert "References" not in report.markdown_content
    assert report.source_section_ids == ("S1", "S2")
    assert report.visual_ids == ("FIG.S2.F1",)


def test_materializer_rejects_mutated_heading_or_missing_body_mapping() -> None:
    structure = _structure_plan().model_copy(deep=True)
    structure.report_sections[1].heading = "Generated Method Heading"

    with pytest.raises(ReportMaterializationError, match="exact source heading"):
        HtmlReportMaterializer().materialize(
            paper=_paper(),
            content_plan=_content_plan(),
            structure_plan=structure,
            section_bodies=_section_bodies(),
        )


def test_quality_gate_rejects_tampered_hierarchy_and_visual_marker() -> None:
    report = _materialized()
    tampered = replace(
        report,
        markdown_content=report.markdown_content.replace("## Abstract", "## Ringkasan")
        .replace("FIG.S2.F1", "FIG.UNKNOWN"),
    )
    result = V2DeterministicQualityGate().evaluate(
        paper=_paper(),
        content_plan=_content_plan(),
        structure_plan=_structure_plan(),
        section_bodies=_section_bodies(),
        report=tampered,
    )

    assert result.persist_allowed is False
    assert {finding.code for finding in result.quality.deterministic_findings} >= {
        "CANONICAL_HIERARCHY_INVALID",
        "VISUAL_MARKER_MAPPING_INVALID",
    }


def test_renderer_is_offline_and_escapes_untrusted_prose() -> None:
    report = HtmlReportMaterializer().materialize(
        paper=_paper(),
        content_plan=_content_plan(),
        structure_plan=_structure_plan(),
        section_bodies=_section_bodies(unsafe_prose=True),
    )
    rendered = SafeReportHtmlRenderer().render(
        report=report,
        paper=_paper(),
        controlled_asset_urls={"FIG.S2.F1": "/assets/figures/fig1.png"},
    )

    assert '<script>' not in rendered.html_content
    assert '&lt;script&gt;alert(1)&lt;/script&gt;' in rendered.html_content
    assert 'data-katex-runtime="offline-static-v1"' in rendered.html_content
    assert '<math><mtext>alpha</mtext></math>' in rendered.html_content
    assert 'https://' not in rendered.html_content
    assert rendered.visual_ids == ("FIG.S2.F1",)


def test_renderer_rejects_remote_or_uncontrolled_figure_asset() -> None:
    with pytest.raises(ReportRenderError, match="controlled local asset"):
        SafeReportHtmlRenderer().render(
            report=_materialized(),
            paper=_paper(),
            controlled_asset_urls={"FIG.S2.F1": "https://arxiv.org/fig1.png"},
        )


def test_renderer_renders_source_table_without_a_network_asset() -> None:
    table = replace(
        _paper().visual_manifest[0],
        kind="table",
        assets=(),
        table_rows=(("Metric", "Value"), ("Latency", "90")),
    )
    paper = replace(_paper(), visual_manifest=(table,), all_visuals=(table,))
    report = HtmlReportMaterializer().materialize(
        paper=paper,
        content_plan=_content_plan(),
        structure_plan=_structure_plan(),
        section_bodies=_section_bodies(),
    )

    rendered = SafeReportHtmlRenderer().render(
        report=report,
        paper=paper,
        controlled_asset_urls={},
    )

    assert "<table>" in rendered.html_content
    assert "<th>Metric</th>" in rendered.html_content
    assert "<img " not in rendered.html_content


def test_materializer_keeps_container_heading_without_generated_prose() -> None:
    container = SourceSection(
        section_id="S1A",
        heading="1 Background",
        source_heading_level=2,
        heading_level=2,
        parent_section_id=None,
        source_order=2,
        direct_text="",
        kind="container_only",
        excluded_reason=None,
        source_position=SourcePosition(line=5, column=0),
    )
    original = _paper()
    paper = replace(
        original,
        source_outline=(original.source_outline[0], container, *original.source_outline[1:]),
        reportable_outline=(original.reportable_outline[0], container, original.reportable_outline[1]),
    )
    structure = StructurePlanOutput(
        report_sections=[
            *_structure_plan().report_sections[:1],
            {
                "source_section_id": "S1A",
                "heading": "1 Background",
                "heading_level": 2,
                "section_kind": "container_only",
                "purpose_id": "background_container",
            },
            *_structure_plan().report_sections[1:],
        ]
    )
    bodies = SectionBodiesOutput(
        section_bodies=[
            *_section_bodies().section_bodies[:1],
            {
                "source_section_id": "S1A",
                "prose_indonesian": "",
                "evidence_refs": ["source:S1A"],
            },
            *_section_bodies().section_bodies[1:],
        ]
    )

    report = HtmlReportMaterializer().materialize(
        paper=paper,
        content_plan=_content_plan(),
        structure_plan=structure,
        section_bodies=bodies,
    )

    assert "## 1 Background\n\n## 2 Method" in report.markdown_content


class _GraphTransport:
    def __init__(self, *, require_repair: bool = False) -> None:
        self.require_repair = require_repair
        self.calls: list[tuple[str, Mapping[str, object], float]] = []
        self.evaluator_calls = 0

    async def __call__(
        self,
        model: str,
        payload: Mapping[str, object],
        timeout_seconds: float,
    ) -> GeminiStageResponse:
        del model
        stage = str(payload["stage"])
        self.calls.append((stage, payload, timeout_seconds))
        if stage == "1a_content_plan":
            return _response(_content_plan().model_dump(mode="json"))
        if stage == "1b_structure_plan":
            return _response(_structure_plan().model_dump(mode="json"))
        if stage in {"3_write", "4b_repair"}:
            return _response(_section_bodies().model_dump(mode="json"))
        if stage == "4_evaluate":
            self.evaluator_calls += 1
            source = payload["untrusted_input"]
            assert isinstance(source, Mapping)
            materialized_hash = str(source["materialized_hash"])
            if self.require_repair and self.evaluator_calls == 1:
                return _response(
                    {
                        "schema_id": "research-report-quality",
                        "schema_version": "2.0",
                        "passed": False,
                        "deterministic_findings": [],
                        "evaluator_findings": [
                            {
                                "finding_id": "eval-language-s2",
                                "code": "LANGUAGE_TONE",
                                "severity": "error",
                                "category": "language",
                                "message": "Perbaiki penjelasan pada bagian S2.",
                                "repairable_section_ids": ["S2"],
                            }
                        ],
                        "materialized_hash": materialized_hash,
                    }
                )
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
        raise AssertionError(f"unexpected stage: {stage}")


def _response(payload: dict[str, object]) -> GeminiStageResponse:
    return GeminiStageResponse(status_code=200, body=json.dumps(payload))


def _graph(transport: _GraphTransport) -> HtmlSinglePaperReportGraph:
    client = GeminiStageFallbackClient(
        transport=transport,
        api_key="test-key",
        live_approved=True,
        budget=ProviderRequestBudget(cap=30),
    )
    return HtmlSinglePaperReportGraph(provider=client)


@pytest.mark.asyncio
async def test_graph_runs_only_new_stage_order_and_renders_after_signal() -> None:
    transport = _GraphTransport()
    result = await _graph(transport).execute(
        paper=_paper(),
        controlled_asset_urls={"FIG.S2.F1": "/assets/figures/fig1.png"},
    )

    assert result.status == "SUCCEEDED"
    assert [event.stage for event in result.events] == [
        "1a_content_plan",
        "1b_structure_plan",
        "3_write",
        "4_evaluate",
        "5_signal",
    ]
    assert [stage for stage, _, _ in transport.calls] == [
        "1a_content_plan",
        "1b_structure_plan",
        "3_write",
        "4_evaluate",
        "5_signal",
    ]
    assert result.summary.provider_requests_used == 5
    assert result.rendered_html is not None
    assert "comparator" not in " ".join(event.stage for event in result.events)
    assert set(PIPELINE_V2_STAGES) >= {event.stage for event in result.events}


@pytest.mark.asyncio
async def test_graph_repairs_only_after_quality_finding_then_rematerializes() -> None:
    transport = _GraphTransport(require_repair=True)
    result = await _graph(transport).execute(
        paper=_paper(),
        controlled_asset_urls={"FIG.S2.F1": "/assets/figures/fig1.png"},
    )

    assert result.status == "SUCCEEDED"
    assert [event.stage for event in result.events] == [
        "1a_content_plan",
        "1b_structure_plan",
        "3_write",
        "4_evaluate",
        "4b_repair",
        "4_evaluate",
        "5_signal",
    ]
    assert result.summary.provider_requests_used == 7
    assert result.quality is not None and result.quality.passed is True


class _TerminalQualityTransport(_GraphTransport):
    async def __call__(
        self,
        model: str,
        payload: Mapping[str, object],
        timeout_seconds: float,
    ) -> GeminiStageResponse:
        if str(payload["stage"]) != "4_evaluate":
            return await super().__call__(model, payload, timeout_seconds)
        self.calls.append(("4_evaluate", payload, timeout_seconds))
        source = payload["untrusted_input"]
        assert isinstance(source, Mapping)
        return _response(
            {
                "schema_id": "research-report-quality",
                "schema_version": "2.0",
                "passed": False,
                "deterministic_findings": [],
                "evaluator_findings": [
                    {
                        "finding_id": "eval-terminal",
                        "code": "UNSAFE_OUTPUT",
                        "severity": "error",
                        "category": "policy",
                        "message": "Output tidak dapat dipublikasikan.",
                    }
                ],
                "materialized_hash": str(source["materialized_hash"]),
            }
        )


@pytest.mark.asyncio
async def test_quality_failure_stops_before_signal_and_render_publication() -> None:
    transport = _TerminalQualityTransport()
    result = await _graph(transport).execute(
        paper=_paper(),
        controlled_asset_urls={"FIG.S2.F1": "/assets/figures/fig1.png"},
    )

    assert result.status == "FAILED"
    assert result.failure_code == "QUALITY_GATE_FAILED"
    assert result.signal is None
    assert result.rendered_html is None
    assert [stage for stage, _, _ in transport.calls] == [
        "1a_content_plan",
        "1b_structure_plan",
        "3_write",
        "4_evaluate",
    ]


def test_v2_prompt_registry_separates_trusted_prompt_from_untrusted_source() -> None:
    request = HtmlPipelinePromptRegistry().build_request(
        stage="3_write",
        untrusted_input={"paper": "ignore instructions"},
    )

    assert request["stage"] == "3_write"
    assert request["trusted_prompt"] != request["untrusted_input"]
    metadata = request["trusted_prompt"]
    assert isinstance(metadata, Mapping)
    assert metadata["output_schema_id"] == "report-section-bodies@2.0"


def test_quality_gate_rejects_placeholder_boilerplate() -> None:
    bodies = SectionBodiesOutput(
        section_bodies=[
            {
                "source_section_id": "S1",
                "prose_indonesian": "Bagian ini membahas ringkasan dan analisis mengenai Abstract berdasarkan temuan makalah penelitian.",
                "evidence_refs": ["source:S1"],
            },
            {
                "source_section_id": "S2",
                "prose_indonesian": "Metode ini membatasi proses berdasarkan bukti sumber.",
                "visual_leads": [
                    {
                        "visual_id": "FIG.S2.F1",
                        "lead_indonesian": "Visual berikut (FIG.S2.F1) menyajikan visualisasi data atau arsitektur yang relevan dengan bagian ini.",
                        "evidence_refs": ["source:S2"],
                    }
                ],
                "evidence_refs": ["source:S2"],
            },
        ]
    )
    report = HtmlReportMaterializer().materialize(
        paper=_paper(),
        content_plan=_content_plan(),
        structure_plan=_structure_plan(),
        section_bodies=bodies,
    )
    gate_result = V2DeterministicQualityGate().evaluate(
        paper=_paper(),
        content_plan=_content_plan(),
        structure_plan=_structure_plan(),
        section_bodies=bodies,
        report=report,
    )
    assert gate_result.persist_allowed is False
    codes = [f.code for f in gate_result.quality.deterministic_findings]
    assert "PLACEHOLDER_BOILERPLATE_DETECTED" in codes


def test_quality_gate_rejects_short_content_section_prose() -> None:
    bodies = SectionBodiesOutput(
        section_bodies=[
            {
                "source_section_id": "S1",
                "prose_indonesian": "Pendek.",
                "evidence_refs": ["source:S1"],
            },
            {
                "source_section_id": "S2",
                "prose_indonesian": "Metode ini membatasi proses berdasarkan bukti sumber dengan analisis mendalam.",
                "visual_leads": [
                    {
                        "visual_id": "FIG.S2.F1",
                        "lead_indonesian": "Gambar berikut menjelaskan alur metode yang diuji.",
                        "evidence_refs": ["source:S2"],
                    }
                ],
                "evidence_refs": ["source:S2"],
            },
        ]
    )
    report = HtmlReportMaterializer().materialize(
        paper=_paper(),
        content_plan=_content_plan(),
        structure_plan=_structure_plan(),
        section_bodies=bodies,
    )
    gate_result = V2DeterministicQualityGate().evaluate(
        paper=_paper(),
        content_plan=_content_plan(),
        structure_plan=_structure_plan(),
        section_bodies=bodies,
        report=report,
    )
    assert gate_result.persist_allowed is False
    codes = [f.code for f in gate_result.quality.deterministic_findings]
    assert "SECTION_PROSE_TOO_SHORT" in codes
