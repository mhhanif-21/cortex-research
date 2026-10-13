from fastapi.testclient import TestClient
from core_service.app import create_app

app = create_app()
client = TestClient(app)

def test_app_boots():
    """TC-001: FastAPI app imports and starts"""
    assert app.title == "Core Service"

def test_health_route_returns_ok():
    """TC-002: GET /health returns 200 safe payload"""
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    # Correlation ID should be in response headers
    assert "X-Correlation-ID" in response.headers

def test_invalid_route_error_has_envelope():
    """TC-003: unknown route/request returns standard error shape with correlation if available"""
    response = client.get("/nonexistent-route")
    assert response.status_code == 404
    data = response.json()
    assert "error" in data
    error = data["error"]
    assert error["code"] == "http_error"
    assert "Not Found" in error["message"]
    assert "correlation_id" in error
    assert "X-Correlation-ID" in response.headers
    assert response.headers["X-Correlation-ID"] == error["correlation_id"]

def test_correlation_id_is_preserved_when_passed():
    """Ensure that if X-Correlation-ID is passed, it is preserved and returned."""
    test_id = "test-correlation-123"
    response = client.get("/health", headers={"X-Correlation-ID": test_id})
    assert response.status_code == 200
    assert response.headers["X-Correlation-ID"] == test_id
