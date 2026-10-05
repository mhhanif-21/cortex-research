"""Fasad pemuatan sumber terikat tenant untuk route worker ``html_single_paper_v2``."""

from __future__ import annotations

from compute_worker.integration.v2_asset_materializer import (
    DEFAULT_ASSET_MAX_BYTES,
    DEFAULT_ASSET_TIMEOUT_SECONDS,
    ControlledAssetMaterializer,
    _ALLOWED_ASSET_TYPES,
    _SAFE_DIGEST,
)
from compute_worker.integration.v2_normalized_paper_loader import (
    AsyncpgV2NormalizedPaperLoader,
    V2ReportAlreadyCommittedError,
    V2SourceStateError,
    _pdf_visual_record,
    _source_identifier,
)


__all__ = [
    "AsyncpgV2NormalizedPaperLoader",
    "ControlledAssetMaterializer",
    "DEFAULT_ASSET_MAX_BYTES",
    "DEFAULT_ASSET_TIMEOUT_SECONDS",
    "V2ReportAlreadyCommittedError",
    "V2SourceStateError",
]
