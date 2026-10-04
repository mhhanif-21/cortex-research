"""Kontrak metadata aset visual privat yang terikat tenant dan pengguna."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from .base import ApiContractModel, CONTRACT_VERSION


class PrivateVisualAssetMetadata(ApiContractModel):
    """Metadata aset gambar privat hasil ekstraksi PDF asli."""

    contract_version: Literal["core.v1"] = CONTRACT_VERSION
    asset_id: UUID
    tenant_id: UUID
    user_id: UUID
    report_id: UUID
    source_pdf_sha256: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    object_key: str = Field(min_length=12, max_length=512, pattern=r"^tenants/[0-9a-f-]+/")
    content_type: Literal["image/png", "image/jpeg"]
    visibility: Literal["private"] = "private"
    created_at: datetime
