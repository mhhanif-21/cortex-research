"""Kontrak command input manual Arxiv untuk pembuatan laporan."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, field_validator

from .base import ApiContractModel, CONTRACT_VERSION
from .report_pipeline import PipelineVersion


class ManualArxivSubmission(ApiContractModel):
    """Command pengajuan Arxiv manual sebelum resolusi metadata dan antrean."""

    contract_version: Literal["core.v1"] = CONTRACT_VERSION
    tenant_id: UUID
    user_id: UUID
    arxiv_input: str = Field(min_length=5, max_length=256)
    withdrawn_confirmation: bool = False
    idempotency_key: str = Field(min_length=16, max_length=128)

    @field_validator("arxiv_input")
    @classmethod
    def require_arxiv_identifier_or_url(cls, value: str) -> str:
        normalized = value.strip()
        is_identifier = re.fullmatch(r"\d{4}\.\d{4,5}(?:v\d+)?", normalized) is not None
        is_url = re.fullmatch(
            r"https://arxiv\.org/(?:abs|pdf)/\d{4}\.\d{4,5}(?:v\d+)?(?:\.pdf)?",
            normalized,
        ) is not None
        if not normalized or not (is_identifier or is_url):
            raise ValueError("arxiv_input must be an Arxiv identifier or https://arxiv.org URL")
        return normalized


class ManualArxivRequest(ApiContractModel):
    """Command Arxiv manual publik dengan scope dari konteks terautentikasi."""

    contract_version: Literal["core.v1"] = CONTRACT_VERSION
    arxiv_input: str = Field(min_length=5, max_length=256)
    withdrawn_confirmation: bool = False
    pipeline_version: PipelineVersion | None = None

    @field_validator("arxiv_input")
    @classmethod
    def require_arxiv_identifier_or_url(cls, value: str) -> str:
        normalized = value.strip()
        if "?" in normalized:
            normalized = normalized.split("?", 1)[0]
        if "#" in normalized:
            normalized = normalized.split("#", 1)[0]
        normalized = normalized.rstrip("/")
        match = re.search(r"(\d{4}\.\d{4,5})(?:v(\d+))?", normalized)
        if not normalized or match is None:
            raise ValueError("arxiv_input must be an Arxiv identifier or https://arxiv.org URL")
        return normalized


class ManualArxivPreviewRequest(ApiContractModel):
    """Permintaan pratinjau metadata, ketersediaan, dan duplikasi paper Arxiv."""

    contract_version: Literal["core.v1"] = CONTRACT_VERSION
    arxiv_input: str = Field(min_length=5, max_length=256)
    pipeline_version: PipelineVersion | None = None

    @field_validator("arxiv_input")
    @classmethod
    def require_arxiv_identifier_or_url(cls, value: str) -> str:
        normalized = value.strip()
        if "?" in normalized:
            normalized = normalized.split("?", 1)[0]
        if "#" in normalized:
            normalized = normalized.split("#", 1)[0]
        normalized = normalized.rstrip("/")
        match = re.search(r"(\d{4}\.\d{4,5})(?:v(\d+))?", normalized)
        if not normalized or match is None:
            raise ValueError("arxiv_input must be an Arxiv identifier or https://arxiv.org URL")
        return normalized


class ManualArxivPreviewResponse(ApiContractModel):
    """Pratinjau metadata aman dengan ketersediaan sumber HTML dan status duplikat."""

    identifier: str
    revision: str
    title: str
    authors: list[str]
    abstract_en: str
    published_at: datetime
    withdrawn: bool
    has_html_source: bool
    source_mode: Literal["native_arxiv_html", "ar5iv_html"] | None = None
    existing_status: Literal["none", "ready", "processing", "deferred"] = "none"
    report_id: UUID | None = None
    paper_id: UUID | None = None
    job_id: UUID | None = None
    message: str | None = None
