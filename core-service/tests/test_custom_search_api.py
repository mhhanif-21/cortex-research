"""Contract and router tests for the on-demand custom paper search API."""

from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from contracts.api.v1.custom_search import (
    CustomSearchCandidate,
    CustomSearchCategory,
    CustomSearchGenerateResponse,
    CustomSearchResponse,
)
from contracts.auth import MembershipStatus, Principal, Role, TenantScope
from core_service.api import custom_search
from core_service.api.dependencies import (
    InvalidTokenError,
    MembershipRepository,
    TokenVerifier,
    set_auth_deps,
)
from core_service.infrastructure.custom_search_runtime import (
    ALLOWED_CATEGORIES,
    CustomSearchError,
    CustomSearchQuotaError,
    InvalidCategoryError,
    NoResultsError,
)
from core_service.middleware.errors import ApplicationError, application_error_handler


class _Verifier(TokenVerifier):
    def verify(self, token: str) -> str:
        if token != "valid":
            raise InvalidTokenError()
        return "11111111-1111-1111-1111-111111111111"


class _Memberships(MembershipRepository):
    def get_principal(self, user_id: str):
        return Principal(
            user_id=user_id,
            scopes=[
                TenantScope(
                    tenant_id="22222222-2222-2222-2222-222222222222",
                    role=Role.OWNER,
                    status=MembershipStatus.ACTIVE,
                )
            ],
        )


class _FakeCustomSearchService:
    def __init__(self) -> None:
        self.search_args: dict | None = None
        self.generate_args: dict | None = None

    async def search(self, **kwargs) -> CustomSearchResponse:
        self.search_args = kwargs
        cat = kwargs.get("category_key")
        keys = [part.strip() for part in (cat or "").split(",") if part.strip()]
        if not keys or any(key not in ALLOWED_CATEGORIES for key in keys):
            raise InvalidCategoryError(f"Kategori '{cat}' tidak dikenali.")

        candidate = CustomSearchCandidate(
            candidate_id=uuid4(),
            arxiv_id="2501.99999",
            revision="v1",
            title="Search Result Paper",
            authors=["Alice", "Bob"],
            abstract_en="Abstract of search result paper.",
            published_at=datetime(2026, 9, 1, tzinfo=timezone.utc),
            source_url="https://arxiv.org/abs/2501.99999v1",
            search_rank=1,
        )
        return CustomSearchResponse(
            session_id=uuid4(),
            category_key=", ".join(keys),
            category_name=", ".join(ALLOWED_CATEGORIES[key][0] for key in keys),
            categories=[
                CustomSearchCategory(category_key=key, category_name=ALLOWED_CATEGORIES[key][0])
                for key in keys
            ],
            candidates=[candidate],
            total_found=10,
            total_excluded=2,
            total_no_html=1,
        )

    async def generate(self, **kwargs) -> CustomSearchGenerateResponse:
        self.generate_args = kwargs
        selected = kwargs.get("selected_candidate_ids", [])
        return CustomSearchGenerateResponse(
            generated_count=len(selected),
            skipped_count=2,
            generated_papers=[
                {"paper_id": str(cid), "job_id": str(uuid4()), "title": "Paper"}
                for cid in selected
            ],
        )


def _client(service: _FakeCustomSearchService | None = None) -> TestClient:
    app = FastAPI()
    app.add_exception_handler(ApplicationError, application_error_handler)
    app.include_router(custom_search.router)
    set_auth_deps(_Verifier(), _Memberships())
    custom_search.set_custom_search_service(service)
    return TestClient(app)


def test_custom_search_endpoint_requires_auth() -> None:
    client = _client(_FakeCustomSearchService())
    response = client.post(
        "/v1/custom-search",
        json={"category_key": "machine-learning", "max_results": 5},
    )
    assert response.status_code == 401


def test_custom_search_endpoint_success() -> None:
    service = _FakeCustomSearchService()
    client = _client(service)
    response = client.post(
        "/v1/custom-search",
        headers={"Authorization": "Bearer valid"},
        json={"category_key": "machine-learning", "max_results": 5},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["category_key"] == "machine-learning"
    assert data["category_name"] == "Machine Learning"
    assert len(data["candidates"]) == 1
    assert data["candidates"][0]["arxiv_id"] == "2501.99999"
    assert service.search_args is not None
    assert service.search_args["tenant_id"] == "22222222-2222-2222-2222-222222222222"
    assert service.search_args["user_id"] == "11111111-1111-1111-1111-111111111111"
    assert service.search_args["category_key"] == "machine-learning"
    assert service.search_args["max_results"] == 5


def test_custom_search_endpoint_invalid_category() -> None:
    service = _FakeCustomSearchService()
    client = _client(service)
    response = client.post(
        "/v1/custom-search",
        headers={"Authorization": "Bearer valid"},
        json={"category_key": "nonexistent-category", "max_results": 5},
    )
    assert response.status_code == 400


def test_custom_search_generate_endpoint_success() -> None:
    service = _FakeCustomSearchService()
    client = _client(service)
    session_id = uuid4()
    candidate_id = uuid4()
    response = client.post(
        f"/v1/custom-search/{session_id}/generate",
        headers={
            "Authorization": "Bearer valid",
            "X-Idempotency-Key": "test-idempotency-key-12345",
        },
        json={"selected_candidate_ids": [str(candidate_id)]},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["generated_count"] == 1
    assert data["skipped_count"] == 2
    assert len(data["generated_papers"]) == 1
    assert service.generate_args is not None
    assert service.generate_args["session_id"] == session_id
    assert service.generate_args["selected_candidate_ids"] == [candidate_id]


class _QuotaFakeCustomSearchService(_FakeCustomSearchService):
    async def generate(self, **kwargs) -> CustomSearchGenerateResponse:
        self.generate_args = kwargs
        raise CustomSearchQuotaError("Kuota generate custom search harian habis.")


def test_custom_search_endpoint_accepts_multiple_categories() -> None:
    service = _FakeCustomSearchService()
    client = _client(service)
    response = client.post(
        "/v1/custom-search",
        headers={"Authorization": "Bearer valid"},
        json={"category_key": "ai,machine-learning", "max_results": 5},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["category_key"] == "ai, machine-learning"
    assert [item["category_key"] for item in data["categories"]] == ["ai", "machine-learning"]
    assert service.search_args is not None
    assert service.search_args["category_key"] == "ai,machine-learning"


def test_custom_search_generate_quota_exhausted_returns_429() -> None:
    service = _QuotaFakeCustomSearchService()
    client = _client(service)
    response = client.post(
        f"/v1/custom-search/{uuid4()}/generate",
        headers={
            "Authorization": "Bearer valid",
            "X-Idempotency-Key": "quota-exhausted-key-0001",
        },
        json={"selected_candidate_ids": [str(uuid4())]},
    )
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "quota_exhausted"
