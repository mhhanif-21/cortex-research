"""Kontrak evaluasi inaktivitas harian pengguna pada zona waktu Jakarta."""

from __future__ import annotations

from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from .base import ApiContractModel, CONTRACT_VERSION, JAKARTA_TIMEZONE


class InactivityDecision(ApiContractModel):
    """Hasil evaluasi satu hari kalender lokal pengguna."""

    contract_version: Literal["core.v1"] = CONTRACT_VERSION
    tenant_id: UUID
    user_id: UUID
    local_date: date
    timezone: Literal["Asia/Jakarta"] = JAKARTA_TIMEZONE
    triage_decision_count: int = Field(ge=0)
    is_inactive: bool

    @model_validator(mode="after")
    def require_consistent_inactivity_result(self) -> "InactivityDecision":
        """Memvalidasi is_inactive konsisten dengan jumlah keputusan triage."""
        if self.is_inactive != (self.triage_decision_count == 0):
            raise ValueError("is_inactive must equal triage_decision_count == 0")
        return self
