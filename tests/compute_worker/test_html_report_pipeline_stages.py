"""Regresi artefak terakhir pada setiap batas kegagalan tahap graph produksi."""

import pytest

from compute_worker.service.gemini_stage_fallback import GeminiStageResponse
from test_html_report_pipeline_v2 import _GraphTransport, _graph, _paper


@pytest.mark.asyncio
@pytest.mark.parametrize("stage,fields", [
    ("1a_content_plan", ()),
    ("1b_structure_plan", ("content_plan",)),
    ("3_write", ("content_plan", "structure_plan")),
    ("4_evaluate", ("content_plan", "structure_plan", "section_bodies", "report")),
    ("4b_repair", ("content_plan", "structure_plan", "section_bodies", "report", "quality")),
    ("5_signal", ("content_plan", "structure_plan", "section_bodies", "report", "quality")),
])
async def test_stage_failure_preserves_only_completed_artifacts(stage, fields):
    """Kegagalan provider mempertahankan hasil tahap sebelumnya tanpa artefak tahap berikutnya."""
    transport = _GraphTransport(require_repair=stage == "4b_repair")

    async def failing_model(model, payload, timeout):
        """Mengganti hanya respons jaringan pada tahap yang sedang diuji."""
        if payload["stage"] == stage:
            return GeminiStageResponse(status_code=401)
        return await transport(model, payload, timeout)

    result = await _graph(failing_model).execute(
        paper=_paper(), controlled_asset_urls={"FIG.S2.F1": "/assets/figures/fig1.png"},
    )
    assert result.status == "FAILED" and result.failure_code == "PROVIDER_CREDENTIAL_UNAVAILABLE"
    actual = {name for name in ["content_plan", "structure_plan", "section_bodies", "report", "quality", "signal", "rendered_html"] if getattr(result, name) is not None}
    assert actual == set(fields)
    assert result.events[-1].stage == stage and result.events[-1].status == "failed"
    assert result.summary.attempts[-1].failure_kind == "credential_unavailable"
