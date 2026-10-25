"""Port repository pengaturan pengguna beserta pengecualian konflik."""

from typing import Optional
from abc import ABC, abstractmethod
from contracts.api.v1 import UserSettings, UserSettingsPatch
from core_service.infrastructure.runtime_bindings import get_runtime_binding, set_runtime_binding

class ConflictError(Exception):
    """Kesalahan konflik versi pada penyimpanan pengaturan."""
    def __init__(self, message: str = "Resource conflict detected due to stale version"):
        """Menetapkan pesan dan metadata kegagalan ConflictError dari parameter konstruktor."""
        super().__init__(message)

class SettingsRepository(ABC):
    """Antarmuka penyimpanan pengaturan pengguna."""
    @abstractmethod
    async def get_settings(self, tenant_id: str, user_id: str) -> UserSettings:
        """Fetch user settings. Return defaults if none exist."""

    @abstractmethod
    async def update_settings(
        self, tenant_id: str, user_id: str, patch: UserSettingsPatch
    ) -> UserSettings:
        """Update settings and increment version. Raises ConflictError if base_version is stale."""

_settings_repo: Optional[SettingsRepository] = None

def set_settings_repo(repo: Optional[SettingsRepository]) -> None:
    """Menetapkan repository pengaturan yang aktif."""
    global _settings_repo
    if set_runtime_binding("settings_repo", repo):
        return
    _settings_repo = repo

def get_settings_repo() -> SettingsRepository:
    """Mengambil repository pengaturan yang aktif."""
    repository = get_runtime_binding("settings_repo", _settings_repo)
    if not repository:
        raise RuntimeError("SettingsRepository not configured")
    return repository
