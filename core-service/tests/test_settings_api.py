"""F134-T18 settings projection and model-status HTTP contracts."""

from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from contracts.api.v1.f134 import OnnxModelStatus
from contracts.auth import MembershipStatus, Principal, Role, TenantScope
from core_service.api import personalization_models, settings
from core_service.api.dependencies import MembershipRepository, TokenVerifier, set_auth_deps
from core_service.infrastructure.configuration_runtime import set_configuration_repo
from core_service.infrastructure.onnx_model_runtime import set_personalization_model_service


class _Verifier(TokenVerifier):
    def verify(self, token: str) -> str:
        assert token == "owner"
        return "22222222-2222-2222-2222-222222222222"


class _Memberships(MembershipRepository):
    def get_principal(self, user_id: str) -> Principal:
        return Principal(
            user_id=user_id,
            scopes=[
                TenantScope(
                    tenant_id="11111111-1111-1111-1111-111111111111",
                    role=Role.OWNER,
                    status=MembershipStatus.ACTIVE,
                )
            ],
        )


class _RecordingConfigurationRepository:
    def __init__(self) -> None:
        self.read_scope: tuple[str, str] | None = None
        self.create_scope: tuple[str, str, str, str | None] | None = None

    async def get_configuration(self, tenant_id: str, user_id: str) -> dict[str, object]:
        self.read_scope = (tenant_id, user_id)
        return {
            "tenant_id": tenant_id,
            "user_id": user_id,
            "current_goal": "server-owned goal",
            "categories": [],
            "topic_slots": [],
            "plans": [],
            "limits": {
                "max_topics": 30,
                "active_topic_slots": 10,
                "max_plans": 7,
                "min_reports": 1,
                "max_reports": 4,
            },
        }

    async def create_category(
        self, tenant_id: str, user_id: str, name: str, description: str | None
    ) -> dict[str, object]:
        self.create_scope = (tenant_id, user_id, name, description)
        return {
            "id": uuid4(),
            "name": name,
            "description": description,
            "is_locked": False,
            "archived": False,
            "version": 1,
        }


class _RecordingModelService:
    def __init__(self) -> None:
        self.scope: tuple[str, str] | None = None

    async def list_statuses(self, *, tenant_id: str, user_id: str) -> list[OnnxModelStatus]:
        self.scope = (tenant_id, user_id)
        return [
            OnnxModelStatus(
                artifact_id="owner-model",
                artifact_version="1.0.0",
                lifecycle_state="registered",
                active=False,
                assignment_version=None,
            )
        ]


def test_f134_t18_settings_and_model_list_derive_scope_from_authentication() -> None:
    configuration = _RecordingConfigurationRepository()
    models = _RecordingModelService()
    set_auth_deps(_Verifier(), _Memberships())
    set_configuration_repo(configuration)  # type: ignore[arg-type]
    set_personalization_model_service(models)  # type: ignore[arg-type]
    app = FastAPI()
    app.include_router(settings.router)
    app.include_router(personalization_models.router)
    headers = {
        "Authorization": "Bearer owner",
        "X-Correlation-ID": str(uuid4()),
    }
    try:
        with TestClient(app) as client:
            configuration_response = client.get("/v1/settings/configuration", headers=headers)
            category_response = client.post(
                "/v1/settings/categories",
                headers=headers,
                json={"name": "Applied ML", "description": "durable"},
            )
            models_response = client.get("/v1/personalization-models", headers=headers)
    finally:
        set_personalization_model_service(None)
        set_configuration_repo(None)
        set_auth_deps(None, None)

    expected_scope = (
        "11111111-1111-1111-1111-111111111111",
        "22222222-2222-2222-2222-222222222222",
    )
    assert configuration_response.status_code == 200
    assert configuration_response.json()["limits"]["max_topics"] == 30
    assert category_response.status_code == 201
    assert category_response.json()["name"] == "Applied ML"
    assert models_response.status_code == 200
    assert models_response.json() == {
        "items": [
            {
                "artifact_id": "owner-model",
                "artifact_version": "1.0.0",
                "lifecycle_state": "registered",
                "active": False,
                "assignment_version": None,
            }
        ]
    }
    assert configuration.read_scope == expected_scope
    assert configuration.create_scope == (*expected_scope, "Applied ML", "durable")
    assert models.scope == expected_scope
