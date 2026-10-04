"""Contract compatibility tests for the owner-decision schemas."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

import pytest
from pydantic import ValidationError

from contracts.api.v1.base import CONTRACT_VERSION
from contracts.api.v1.custom_search import (
    CustomSearchCandidate,
    CustomSearchGenerateRequest,
    CustomSearchGenerateResponse,
    CustomSearchRequest,
    CustomSearchResponse,
)
from contracts.api.v1.inactivity import InactivityDecision
from contracts.api.v1.manual_arxiv import (
    ManualArxivPreviewRequest,
    ManualArxivPreviewResponse,
    ManualArxivSubmission,
)
from contracts.api.v1.model_routes import (
    GEMINI_MODEL_IDS,
    MODEL_ROUTE_KEYS,
    ModelRoute,
    ModelRouteFallbackDecision,
    ModelRouteSet,
)
from contracts.api.v1.onnx_models import (
    OnnxModelManifest,
    OnnxModelMetrics,
    OnnxModelUploadCommand,
)
from contracts.api.v1.owner_profile import OwnerProfileSeedManifest
from contracts.api.v1.private_assets import PrivateVisualAssetMetadata


TENANT_ID = UUID("11111111-1111-1111-1111-111111111111")
USER_ID = UUID("22222222-2222-2222-2222-222222222222")
REPORT_ID = UUID("33333333-3333-3333-3333-333333333333")
ASSET_ID = UUID("44444444-4444-4444-4444-444444444444")
UPLOAD_ID = UUID("55555555-5555-5555-5555-555555555555")
SHA256 = "sha256:" + "a" * 64


def _route(route_key: str, order: tuple[str, str, str, str] = GEMINI_MODEL_IDS) -> ModelRoute:
    return ModelRoute(route_key=route_key, model_order=order)


def _manifest() -> OnnxModelManifest:
    return OnnxModelManifest(
        artifact_id="owner-reranker",
        artifact_version="1.0.0",
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        onnx_opset=17,
        runtime="onnxruntime-1.18",
        input_schema_version="paper-interest-features.v1",
        embedding_model_version="self-hosted-model.v1",
        output_schema_version="personalization-output.v1",
        input_dimension=4,
        output_dimension=1,
        sha256=SHA256,
        metrics_ref="private://evaluations/owner-reranker.json",
        created_at=datetime(2026, 8, 30, tzinfo=timezone.utc),
    )


def test_model_routes_require_exact_allowlist_and_preserve_order() -> None:
    route = _route("daily.ranking", tuple(reversed(GEMINI_MODEL_IDS)))

    assert route.contract_version == CONTRACT_VERSION
    assert route.model_order == tuple(reversed(GEMINI_MODEL_IDS))

    with pytest.raises(ValidationError):
        _route("daily.ranking", (GEMINI_MODEL_IDS[0],) * 4)

    with pytest.raises(ValidationError):
        ModelRoute.model_validate(
            {"route_key": "unknown.route", "model_order": list(GEMINI_MODEL_IDS)}
        )


def test_model_route_set_rejects_missing_or_duplicate_keys() -> None:
    complete = ModelRouteSet(routes=tuple(_route(key) for key in MODEL_ROUTE_KEYS))
    assert [route.route_key for route in complete.routes] == list(MODEL_ROUTE_KEYS)

    with pytest.raises(ValidationError):
        ModelRouteSet(routes=complete.routes[:-1])

    with pytest.raises(ValidationError):
        ModelRouteSet(routes=complete.routes[:-1] + (complete.routes[0],))


def test_fallback_contract_allows_only_typed_retryable_outcomes() -> None:
    assert ModelRouteFallbackDecision(
        route_key="daily.ranking",
        failure_kind="schema_invalid",
        fallback_permitted=True,
    ).fallback_permitted

    with pytest.raises(ValidationError):
        ModelRouteFallbackDecision(
            route_key="daily.ranking",
            failure_kind="credential",
            fallback_permitted=True,
        )


def test_inactivity_and_manual_arxiv_contracts_are_fail_closed() -> None:
    assert InactivityDecision(
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        local_date="2026-08-30",
        triage_decision_count=0,
        is_inactive=True,
    ).timezone == "Asia/Jakarta"

    with pytest.raises(ValidationError):
        InactivityDecision(
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            local_date="2026-08-30",
            triage_decision_count=1,
            is_inactive=True,
        )

    assert ManualArxivSubmission(
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        arxiv_input="2401.12345v2",
        idempotency_key="manual-arxiv-request-001",
    ).arxiv_input == "2401.12345v2"

    with pytest.raises(ValidationError):
        ManualArxivSubmission(
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            arxiv_input="not-an-arxiv-id",
            idempotency_key="manual-arxiv-request-001",
        )

    with pytest.raises(ValidationError):
        ManualArxivSubmission(
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            arxiv_input="https://arxiv.org/abs/not-an-id",
            idempotency_key="manual-arxiv-request-001",
        )


def test_manual_arxiv_preview_contract_validation() -> None:
    req = ManualArxivPreviewRequest(arxiv_input="2401.12345")
    assert req.arxiv_input == "2401.12345"

    with pytest.raises(ValidationError):
        ManualArxivPreviewRequest(arxiv_input="not-valid")

    resp = ManualArxivPreviewResponse(
        identifier="2401.12345",
        revision="v1",
        title="Sample Paper",
        authors=["Author One"],
        abstract_en="Abstract",
        published_at=datetime.now(timezone.utc),
        withdrawn=False,
        has_html_source=True,
        source_mode="native_arxiv_html",
        existing_status="none",
    )
    assert resp.has_html_source is True
    assert resp.existing_status == "none"


def test_profile_asset_and_onnx_contracts_enforce_scope_and_private_metadata() -> None:
    seed = OwnerProfileSeedManifest()
    assert len(seed.categories) == 14
    assert seed.active_topic_slots == tuple(range(1, 11))

    asset = PrivateVisualAssetMetadata(
        asset_id=ASSET_ID,
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        report_id=REPORT_ID,
        source_pdf_sha256=SHA256,
        object_key=f"tenants/{TENANT_ID}/reports/{REPORT_ID}/figure-1.png",
        content_type="image/png",
        created_at=datetime(2026, 8, 30, tzinfo=timezone.utc),
    )
    assert asset.visibility == "private"

    upload = OnnxModelUploadCommand(
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        upload_id=UPLOAD_ID,
        content_type="application/onnx",
        byte_size=1024,
        manifest=_manifest(),
        metrics=OnnxModelMetrics(
            accuracy=0.8,
            precision_at_k=0.75,
            expected_calibration_error=0.1,
            sample_count=30,
            evaluation_ref="private://evaluations/owner-reranker.json",
        ),
    )
    assert upload.manifest.format == "onnx"

    with pytest.raises(ValidationError):
        OnnxModelUploadCommand(
            tenant_id=TENANT_ID,
            user_id=UUID("66666666-6666-6666-6666-666666666666"),
            upload_id=UPLOAD_ID,
            content_type="application/onnx",
            byte_size=1024,
            manifest=_manifest(),
        )


def test_f134_json_schema_is_additive_and_forbids_unknown_fields() -> None:
    schema = ModelRoute.model_json_schema()
    assert schema["properties"]["contract_version"]["default"] == CONTRACT_VERSION
    assert schema["additionalProperties"] is False

    with pytest.raises(ValidationError):
        ModelRoute.model_validate(
            {
                "route_key": "daily.ranking",
                "model_order": list(GEMINI_MODEL_IDS),
                "unexpected": "breaking",
            }
        )


def test_custom_search_contracts_validation() -> None:
    req = CustomSearchRequest(category_key="machine-learning", max_results=5)
    assert req.contract_version == CONTRACT_VERSION
    assert req.category_key == "machine-learning"
    assert req.max_results == 5

    with pytest.raises(ValidationError):
        CustomSearchRequest(category_key="ai", max_results=0)

    with pytest.raises(ValidationError):
        CustomSearchRequest(category_key="ai", max_results=11)

    candidate_id = UUID("77777777-7777-7777-7777-777777777777")
    candidate = CustomSearchCandidate(
        candidate_id=candidate_id,
        arxiv_id="2501.12345",
        revision="v1",
        title="Test Paper",
        authors=["Author One", "Author Two"],
        abstract_en="Abstract content",
        published_at=datetime(2026, 9, 1, tzinfo=timezone.utc),
        source_url="https://arxiv.org/abs/2501.12345v1",
        search_rank=1,
    )
    session_id = UUID("88888888-8888-8888-8888-888888888888")
    resp = CustomSearchResponse(
        session_id=session_id,
        category_key="machine-learning",
        category_name="Machine Learning",
        candidates=[candidate],
        total_found=10,
        total_excluded=5,
        total_no_html=4,
    )
    assert resp.session_id == session_id
    assert len(resp.candidates) == 1
    assert resp.candidates[0].search_rank == 1

    gen_req = CustomSearchGenerateRequest(selected_candidate_ids=[candidate_id])
    assert gen_req.selected_candidate_ids == [candidate_id]

    with pytest.raises(ValidationError):
        CustomSearchGenerateRequest(selected_candidate_ids=[])

    gen_resp = CustomSearchGenerateResponse(
        generated_count=1,
        skipped_count=0,
        generated_papers=[{"paper_id": str(candidate_id), "job_id": str(session_id), "title": "Test Paper"}],
    )
    assert gen_resp.generated_count == 1

