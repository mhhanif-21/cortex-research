"""Model dasar dan konstanta bersama untuk kontrak API Cortex Research."""

from __future__ import annotations

from pydantic import ConfigDict

from ...validation import ContractBaseModel

CONTRACT_VERSION = "core.v1"
JAKARTA_TIMEZONE = "Asia/Jakarta"


class ApiContractModel(ContractBaseModel):
    """Model dasar kontrak JSON API yang menolak field tak dikenal."""

    model_config = ConfigDict(extra="forbid", strict=False, populate_by_name=True)
