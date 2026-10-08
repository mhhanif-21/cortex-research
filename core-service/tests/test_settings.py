from uuid import uuid4
import pytest
from fastapi.testclient import TestClient

from core_service.app import create_app
from core_service.domain.settings_repository import SettingsRepository, set_settings_repo, ConflictError
from contracts.api.v1 import UserSettings, UserSettingsPatch
from contracts.auth import Principal, TenantScope, Role, MembershipStatus
from core_service.api.dependencies import set_auth_deps, TokenVerifier, MembershipRepository, InvalidTokenError
from contracts.report_formats import SUPPORTED_PIPELINE_VERSIONS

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

class FakeSettingsRepo(SettingsRepository):
    def __init__(self):
        self.settings = UserSettings(
            timezone="UTC",
            fetch_time="08:00",
            notification_time="09:00",
            version=1
        )
        
    async def get_settings(self, tenant_id: str, user_id: str) -> UserSettings:
        return self.settings
        
    async def update_settings(self, tenant_id: str, user_id: str, patch: UserSettingsPatch) -> UserSettings:
        if patch.base_version and patch.base_version != self.settings.version:
            raise ConflictError()
            
        if patch.timezone: self.settings.timezone = patch.timezone
        if patch.fetch_time: self.settings.fetch_time = patch.fetch_time
        if patch.notification_time: self.settings.notification_time = patch.notification_time
        if patch.generation_config is not None:
            selected = patch.generation_config.get("default_pipeline_version")
            if selected is not None and selected not in SUPPORTED_PIPELINE_VERSIONS:
                raise ValueError("generation_config.default_pipeline_version is not supported")
        self.settings.version += 1
        return self.settings

@pytest.fixture(autouse=True)
def setup_deps():
    set_auth_deps(FakeTokenVerifier(), FakeMembershipRepo())
    set_settings_repo(FakeSettingsRepo())
    yield
    set_auth_deps(None, None)
    set_settings_repo(None)

client = TestClient(app)

def test_get_settings_no_auth():
    resp = client.get("/v1/settings", headers={"X-Correlation-ID": str(uuid4())})
    assert resp.status_code == 401

def test_get_settings_success():
    resp = client.get("/v1/settings", headers={"X-Correlation-ID": str(uuid4()), "Authorization": "Bearer valid"})
    assert resp.status_code == 200
    assert resp.json()["timezone"] == "UTC"

def test_patch_settings_success():
    # Re-instantiate repo to isolate test state
    set_settings_repo(FakeSettingsRepo())
    
    resp = client.patch(
        "/v1/settings", 
        headers={"X-Correlation-ID": str(uuid4()), "Idempotency-Key": str(uuid4()), "Authorization": "Bearer valid"},
        json={"timezone": "Asia/Jakarta", "base_version": 1}
    )
    assert resp.status_code == 200
    assert resp.json()["timezone"] == "Asia/Jakarta"
    assert resp.json()["version"] == 2

def test_patch_conflict():
    set_settings_repo(FakeSettingsRepo())
    
    resp = client.patch(
        "/v1/settings", 
        headers={"X-Correlation-ID": str(uuid4()), "Idempotency-Key": str(uuid4()), "Authorization": "Bearer valid"},
        json={"timezone": "Asia/Jakarta", "base_version": 999}
    )
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "conflict"


def test_patch_rejects_unknown_report_format_default():
    set_settings_repo(FakeSettingsRepo())

    resp = client.patch(
        "/v1/settings",
        headers={"X-Correlation-ID": str(uuid4()), "Idempotency-Key": str(uuid4()), "Authorization": "Bearer valid"},
        json={"generation_config": {"default_pipeline_version": "unknown_v9"}, "base_version": 1},
    )
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "validation_error"
