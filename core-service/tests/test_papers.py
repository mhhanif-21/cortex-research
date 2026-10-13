from uuid import uuid4
from datetime import date, datetime
import pytest
from fastapi.testclient import TestClient

from core_service.app import create_app
from core_service.domain.paper_repository import AsyncPaperReadRepository, set_paper_read_repo
from contracts.api.v1 import Paper, PaperPage, DailyList
from contracts.auth import Principal, TenantScope, Role, MembershipStatus
from core_service.api.dependencies import set_auth_deps, TokenVerifier, MembershipRepository, InvalidTokenError

app = create_app()

class FakeTokenVerifier(TokenVerifier):
    def verify(self, token: str) -> str:
        if token == "valid": return "u1"
        raise InvalidTokenError()

class FakeMembershipRepo(MembershipRepository):
    def get_principal(self, user_id: str):
        if user_id == "u1":
            return Principal(
                user_id=user_id,
                scopes=[TenantScope(tenant_id="t1", role=Role.OWNER, status=MembershipStatus.ACTIVE)]
            )
        return None

class FakePaperRepo(AsyncPaperReadRepository):
    def __init__(self):
        self.p1 = Paper(
            id="123e4567-e89b-12d3-a456-426614174000",
            arxiv_id="2101.00001",
            source_revision="v1",
            title="A Test Paper",
            authors=["Alice", "Bob"],
            abstract_en="This is a test abstract.",
            published_at=datetime.utcnow(),
            status="PENDING_TRIAGE",
            version=1
        )
        self.dl1 = DailyList(
            id="223e4567-e89b-12d3-a456-426614174001",
            local_date=date(2026, 8, 5),
            status="GENERATED",
            items=[self.p1.model_copy(update={"triage_state": "selected"})]
        )

    async def list_papers(self, tenant_id: str, user_id: str, cursor: str | None, page_size: int) -> PaperPage:
        return PaperPage(items=[self.p1], next_cursor=None)
        
    async def get_paper(self, tenant_id: str, user_id: str, paper_id: str) -> Paper | None:
        if paper_id == self.p1.id:
            return self.p1
        return None

    async def get_daily_list(self, tenant_id: str, user_id: str, local_date: date) -> DailyList | None:
        if local_date == self.dl1.local_date:
            return self.dl1
        return None

    async def get_recent_rejected_papers(self, tenant_id: str, user_id: str, cursor: str | None, page_size: int):
        return PaperPage(items=[], next_cursor=None)

    async def get_pending_papers(self, tenant_id: str, user_id: str, cursor: str | None, page_size: int):
        return PaperPage(items=[], next_cursor=None)

    async def list_papers_by_status(self, tenant_id: str, user_id: str, status: str, cursor: str | None = None, page_size: int = 25):
        items = [self.p1] if self.p1.status == status else []
        return PaperPage(items=items, next_cursor=None)

@pytest.fixture(autouse=True)
def setup_deps():
    set_auth_deps(FakeTokenVerifier(), FakeMembershipRepo())
    set_paper_read_repo(FakePaperRepo())
    yield
    set_auth_deps(None, None)
    set_paper_read_repo(None)

client = TestClient(app)

def test_list_papers_no_auth():
    resp = client.get("/v1/papers", headers={"X-Correlation-ID": str(uuid4())})
    assert resp.status_code == 401

def test_list_papers_success():
    resp = client.get("/v1/papers", headers={"X-Correlation-ID": str(uuid4()), "Authorization": "Bearer valid"})
    assert resp.status_code == 200
    assert len(resp.json()["items"]) == 1
    assert resp.json()["items"][0]["title"] == "A Test Paper"
    assert resp.json()["items"][0]["triage_state"] is None

def test_get_paper_not_found():
    resp = client.get(
        "/v1/papers/00000000-0000-0000-0000-000000000000",
        headers={"X-Correlation-ID": str(uuid4()), "Authorization": "Bearer valid"}
    )
    assert resp.status_code == 404

def test_get_daily_list_success():
    resp = client.get(
        "/v1/daily-lists/2026-08-05",
        headers={"X-Correlation-ID": str(uuid4()), "Authorization": "Bearer valid"}
    )
    assert resp.status_code == 200
    assert len(resp.json()["items"]) == 1
    assert resp.json()["items"][0]["triage_state"] == "selected"
