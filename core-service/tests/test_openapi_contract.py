from pathlib import Path
import yaml
import pytest
from core_service.app import create_app

app = create_app()

@pytest.fixture(scope="module")
def api_spec():
    """Membaca kontrak kanonik dari root proyek tanpa bergantung pada mount Docker."""
    spec_path = Path(__file__).resolve().parents[2] / "contracts/openapi/core-v1.yaml"
    assert spec_path.is_file(), "Canonical API specification is missing"
        
    with open(spec_path, "r") as f:
        return yaml.safe_load(f)

@pytest.fixture(scope="module")
def app_openapi():
    return app.openapi()

def test_openapi_parse_success(app_openapi):
    assert app_openapi is not None
    assert "paths" in app_openapi

def test_implemented_path_missing_from_openapi(api_spec, app_openapi):
    spec_paths = set(api_spec.get("paths", {}).keys())
    app_paths = set(app_openapi.get("paths", {}).keys())
    
    # We only care about /v1/ endpoints implemented in 
    s2_endpoints = {
        "/v1/settings",
        "/v1/papers",
        "/v1/papers/{paper_id}",
        "/v1/papers/{paper_id}/triage",
        "/v1/daily-lists/{local_date}",
        "/v1/sync/mutations",
        "/v1/jobs/{job_id}"
    }
    
    for endpoint in s2_endpoints:
        # Assert that the endpoint we implemented exists in the YAML spec
        assert endpoint in spec_paths, f"Endpoint {endpoint} missing from YAML spec"
        # Assert that the endpoint we implemented is actually exposed by the app
        assert endpoint in app_paths, f"Endpoint {endpoint} missing from implemented app"

def test_command_missing_required_header_check(app_openapi):
    # For triage and sync mutations, X-Correlation-ID is required
    command_paths = {
        "/v1/papers/{paper_id}/triage": "post",
        "/v1/sync/mutations": "post"
    }
    
    for path, method in command_paths.items():
        operation = app_openapi["paths"][path][method]
        parameters = operation.get("parameters", [])
        
        # Check if x-correlation-id exists and is required
        headers = [p for p in parameters if p.get("in") == "header"]
        header_names = [p.get("name", "").lower() for p in headers]
        
        assert "x-correlation-id" in header_names, f"X-Correlation-ID missing in {method.upper()} {path}"
        
        correlation_param = next(p for p in headers if p.get("name", "").lower() == "x-correlation-id")
        assert correlation_param.get("required") is True, f"X-Correlation-ID must be required in {method.upper()} {path}"

@pytest.mark.parametrize("status,path", [(401, "/v1/papers"), (404, "/missing-contract-route"), (422, "/contract-query")])
def test_error_envelope_mismatch(api_spec, status, path):
    """Memastikan error HTTP nyata sesuai status dan bentuk kontrak executable."""
    from uuid import uuid4
    from fastapi.testclient import TestClient
    from contracts.api.v1.error_envelope import ErrorEnvelope

    application = create_app()

    @application.get("/contract-query")
    def query(value: int):
        """Menyediakan boundary validasi query tanpa autentikasi untuk pengujian."""
        return value

    correlation = str(uuid4())
    response = TestClient(application).get(path, headers={"X-Correlation-ID": correlation})
    assert response.status_code == status
    payload = response.json()
    validated = ErrorEnvelope.model_validate_json(response.content)
    schema = api_spec["components"]["schemas"]["ErrorEnvelope"]
    assert set(schema["required"]) <= payload.keys()
    error_schema = schema["properties"]["error"]
    assert set(error_schema["required"]) <= payload["error"].keys()
    assert str(validated.error.correlation_id) == correlation
    assert validated.error.code and validated.error.message
    assert isinstance(validated.error.details, dict)


def test_phase2_openapi_contains_published_fields_and_routes(api_spec, app_openapi):
    """Memastikan kontrak Fase 2 mencantumkan seluruh field baru dan endpoint publik."""
    from contracts.api.v1.dashboard import ArxivDailyCount, ResearchMetrics

    schemas = api_spec["components"]["schemas"]
    assert set(ResearchMetrics.model_fields) <= set(schemas["ResearchMetrics"]["properties"])
    assert set(ArxivDailyCount.model_fields) <= set(schemas["ArxivDailyCount"]["properties"])
    assert {"decision", "decision_actor", "decided_at", "report_status", "category_name"} <= set(schemas["Paper"]["properties"])
    assert {"available_at", "expires_at", "finalized_at", "finalized_by", "can_select"} <= set(schemas["DailyList"]["properties"])
    assert "get" in api_spec["paths"]["/v1/reports/facets"]
    assert "post" in api_spec["paths"]["/v1/notifications/read-all"]
    assert "unread_count" in schemas["NotificationPage"]["properties"]
    from contracts.api.v1.papers import AuditEntry

    assert set(AuditEntry.model_fields) == set(schemas["AuditEntry"]["properties"])
    assert schemas["AuditEntry"]["required"] == app_openapi["components"]["schemas"]["AuditEntry"]["required"]
    audit = api_spec["paths"]["/v1/audit/triage"]["get"]
    assert audit["responses"]["200"]["content"]["application/json"]["schema"]["items"]["$ref"].endswith("/AuditEntry")
    assert "get" in app_openapi["paths"]["/v1/audit/triage"]
