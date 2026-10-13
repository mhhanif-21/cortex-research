from uuid import uuid4
import pytest
from fastapi.testclient import TestClient

from core_service.app import create_app
from core_service.domain.settings_repository import SettingsRepository, set_settings_repo, ConflictError
from core_service.infrastructure import category_catalog_runtime
from core_service.infrastructure.category_catalog_runtime import (
    load_arxiv_catalog,
    parse_taxonomy_html,
    reset_arxiv_catalog_cache,
)
from contracts.api.v1 import UserSettings, UserSettingsPatch
from contracts.auth import Principal, TenantScope, Role, MembershipStatus
from core_service.api.dependencies import set_auth_deps, TokenVerifier, MembershipRepository, InvalidTokenError
from contracts.report_formats import SUPPORTED_PIPELINE_VERSIONS


_DYNAMIC_CATALOG_HTML = """
<h2 class="accordion-head" id="accordion-head-grp_computer-science">
  <button type="button" class="accordion-toggle" aria-expanded="false">
    <span class="accordion-caret" aria-hidden="true"></span>
    Computer Science
  </button>
</h2>
<div class="accordion-body" id="accordion-panel-grp_computer-science">
  <div class="columns divided">
    <h4>cs.AI <span>(Artificial Intelligence)</span></h4>
  </div>
  <div class="columns divided">
    <h4>cs.LG <span>(Machine Learning)</span></h4>
  </div>
</div>
<h2 class="accordion-head" id="accordion-head-grp_physics">
  <button type="button" class="accordion-toggle" aria-expanded="false">
    <span class="accordion-caret" aria-hidden="true"></span>
    Physics
  </button>
</h2>
<div class="accordion-body" id="accordion-panel-grp_physics">
  <div class="columns divided">
    <h4>physics.optics <span>(Optics)</span></h4>
  </div>
</div>
"""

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


def test_catalog_parser_builds_two_level_system_taxonomy():
    groups = parse_taxonomy_html(_DYNAMIC_CATALOG_HTML)

    assert [(group.key, group.name) for group in groups] == [
        ("computer-science", "Computer Science"),
        ("physics", "Physics"),
    ]
    assert [sub.key for sub in groups[0].subcategories] == ["ai", "machine-learning"]
    assert [sub.arxiv_category for sub in groups[1].subcategories] == ["physics.optics"]


@pytest.mark.asyncio
async def test_catalog_loader_prefers_live_source_and_falls_back(monkeypatch):
    reset_arxiv_catalog_cache()
    monkeypatch.setattr(category_catalog_runtime, "_fetch_taxonomy_html", lambda url: _DYNAMIC_CATALOG_HTML)
    groups, source = await load_arxiv_catalog()
    assert source == "arxiv_live"
    assert groups[0].key == "computer-science"

    reset_arxiv_catalog_cache()

    def _offline(url: str) -> str:
        raise OSError("offline")

    monkeypatch.setattr(category_catalog_runtime, "_fetch_taxonomy_html", _offline)
    fallback_groups, fallback_source = await load_arxiv_catalog()
    assert fallback_source == "curated"
    fallback_keys = {
        subcategory.key for group in fallback_groups for subcategory in group.subcategories
    }
    assert {"physics-optics", "q-fin-st", "q-bio-nc", "stat-ap"} <= fallback_keys
    reset_arxiv_catalog_cache()
