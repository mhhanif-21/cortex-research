"""Memastikan kontrak Studio dan dokumen bersama sesuai model serta router aktual."""

import json
from pathlib import Path

import yaml

from contracts.api.v1.format_studio import StudioMessageRequest, StudioPublishRequest, CustomReportRequest
from contracts.api.v1.format_studio_responses import StudioMessageResponse
from contracts.api.v1.report_pipeline import ReportGenerateRequest
from contracts.report_document import ReportDocument
from core_service.app import create_app

ROOT = Path(__file__).resolve().parents[2]


def test_studio_paths_and_contract_models_match_implemented_backend():
    """Menolak endpoint hilang, referensi skema putus atau input custom yang terdokumentasi keliru."""
    path = ROOT / "contracts/openapi/core-v1.yaml"
    canonical = ROOT / "docs/design/03_api-data/api-openapi-contracts/core-v1.yaml"
    document = yaml.safe_load(path.read_text())
    if canonical.exists():
        assert document == yaml.safe_load(canonical.read_text())
    actual = create_app().openapi()
    feature_paths = {name for name in actual["paths"] if name.startswith(("/v1/format-studio/", "/v1/report-formats"))}
    feature_paths.update({"/v1/custom-reports", "/v1/reports/{report_id}/document"})
    for name in feature_paths:
        assert name in document["paths"]
        for method in actual["paths"][name]:
            assert method in document["paths"][name]
    schemas = document["components"]["schemas"]
    for model in (StudioMessageRequest, StudioPublishRequest, CustomReportRequest, ReportGenerateRequest, ReportDocument,
                  StudioMessageResponse):
        assert set(schemas[model.__name__]["properties"]) == set(model.model_fields)
        assert schemas[model.__name__].get("required", []) == model.model_json_schema().get("required", [])
    for name in feature_paths:
        for reference in _references(document["paths"][name]):
            assert _resolve(document, reference) is not None
    assert "custom_format_v1" not in schemas["ReportGenerateRequest"]["properties"]["pipeline_version"]["anyOf"][0]["enum"]


def _references(value):
    """Menemukan referensi lokal tanpa bergantung pada urutan serialisasi YAML."""
    import re

    return re.findall(r'"\$ref": "(#[^"]+)"', json.dumps(value))


def _resolve(document, reference):
    """Membaca target JSON pointer agar kesalahan kontrak terdeteksi sebelum client dibuat."""
    current = document
    for key in reference.removeprefix("#/").split("/"):
        current = current[key.replace("~1", "/").replace("~0", "~")]
    return current
