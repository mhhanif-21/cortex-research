"""Skema kontrak pengaturan pengguna, kategori, dan topik riset."""

from datetime import date
from typing import Optional, Dict, Any
from uuid import UUID
from pydantic import BaseModel, Field

class UserSettings(BaseModel):
    """Pengaturan pengguna beserta jadwal fetch, notifikasi, dan konfigurasi generasi."""
    timezone: str = Field(..., description="User's timezone string, e.g. UTC or Asia/Jakarta")
    fetch_time: str = Field(..., description="Time to fetch papers, e.g. 08:00")
    notification_time: str = Field(..., description="Time to send notification, e.g. 09:00")
    reminder_time: str = Field(default="10:00", description="Time to send reminder, e.g. 10:00")
    generation_config: Optional[Dict[str, Any]] = Field(default=None, description="Report generation config")
    personalization_config: Optional[Dict[str, Any]] = Field(default=None, description="User personalization config")
    version: Optional[int] = Field(default=None, description="Concurrency version")

class UserSettingsPatch(BaseModel):
    """Patch parsial pengaturan pengguna."""
    timezone: Optional[str] = None
    fetch_time: Optional[str] = None
    notification_time: Optional[str] = None
    reminder_time: Optional[str] = None
    generation_config: Optional[Dict[str, Any]] = None
    personalization_config: Optional[Dict[str, Any]] = None
    base_version: Optional[int] = Field(default=None, description="Base version for conflict detection")


class GoalReplace(BaseModel):
    """Permintaan penggantian teks goal riset pengguna."""
    goal_text: str = Field(min_length=1, max_length=4000)


class CategoryStatePatch(BaseModel):
    """Patch status kategori untuk penguncian atau pengarsipan."""
    is_locked: Optional[bool] = None
    archived: Optional[bool] = None


class CategoryCreate(BaseModel):
    """Persist one owner-defined category without accepting a client scope."""

    name: str = Field(min_length=1, max_length=120)
    description: Optional[str] = Field(default=None, max_length=2000)


class ConfigurationCategory(BaseModel):
    """Redacted category state used by the authenticated settings editor."""

    id: UUID
    name: str
    description: Optional[str] = None
    is_locked: bool
    archived: bool
    version: int


class ConfigurationTopicSlot(BaseModel):
    """One persisted ranked topic and its server-calculated active state."""

    category_id: UUID
    rank: int = Field(ge=1, le=30)
    is_active: bool
    temporary_pin: bool


class ConfigurationPlan(BaseModel):
    """One durable topic-plan summary; category order remains explicit."""

    id: UUID
    start_date: date
    end_date: date
    status: str
    category_ids: list[UUID]
    generation_config: Dict[str, int]


class ConfigurationLimits(BaseModel):
    """Limits sourced by Core so Flutter never invents configuration bounds."""

    max_topics: int = Field(ge=1)
    active_topic_slots: int = Field(ge=1)
    max_plans: int = Field(ge=1)
    min_reports: int = Field(ge=1)
    max_reports: int = Field(ge=1)


class ConfigurationSnapshot(BaseModel):
    """Authenticated durable configuration projection for the settings UI."""

    tenant_id: UUID
    user_id: UUID
    current_goal: Optional[str] = None
    categories: list[ConfigurationCategory]
    topic_slots: list[ConfigurationTopicSlot]
    plans: list[ConfigurationPlan]
    limits: ConfigurationLimits


class TopicReplace(BaseModel):
    """Permintaan penggantian daftar topik kategori pengguna."""
    category_ids: list[str] = Field(min_length=1, max_length=30)


class CategoryCatalogSubcategory(BaseModel):
    """Satu subkategori sistem pada katalog dua tingkat."""

    key: str
    name: str
    arxiv_category: str


class CategoryCatalogGroup(BaseModel):
    """Kategori induk sistem beserta seluruh subkategorinya."""

    key: str
    name: str
    subcategories: list[CategoryCatalogSubcategory]


class CategoryCatalog(BaseModel):
    """Katalog kategori sistem dua tingkat dengan asal sumbernya."""

    source: str
    groups: list[CategoryCatalogGroup]


class CategorySelectionReplace(BaseModel):
    """Pilihan subkategori sistem yang menggantikan seluruh slot aktif harian."""

    subcategory_keys: list[str] = Field(min_length=1, max_length=10)


class TopicPlanCreate(BaseModel):
    """Permintaan pembuatan rencana topik untuk rentang tanggal tertentu."""
    start_date: date
    end_date: date
    category_ids: list[str] = Field(min_length=1, max_length=30)
    generation_config: Optional[Dict[str, int]] = None
