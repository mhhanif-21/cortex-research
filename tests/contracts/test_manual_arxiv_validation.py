"""Pengujian validasi referensi Arxiv pada seluruh schema input manual."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from contracts.api.v1.manual_arxiv import (
    ManualArxivPreviewRequest,
    ManualArxivRequest,
    ManualArxivSubmission,
)
from contracts.arxiv import ManualArxivError, parse_arxiv_reference


INVALID_REFERENCES = (
    "https://foreign.example/2401.12345", "https://arxiv.org.evil/abs/2401.12345",
    "https://arxiv.org@evil.example/abs/2401.12345", "paper 2401.12345 please",
    "2401.12345suffix", "2401.12345v0", "2401.12345v02", "2401.123456",
    "2400.12345", "2413.12345", "https://arxiv.org/abs/2401.12345.pdf",
    "https://arxiv.org/abs/2401.12345/extra", "https://arxiv.org:443/abs/2401.12345",
    "http://arxiv.org/abs/2401.12345", "arxiv.org/abs/2401.12345",
    "https://arxiv.org/abs/2401.12345?redirect=https://foreign.example",
    "https://arxiv.org/abs/2401.12345#unexpected", "https://arxiv.org/abs/2401.\n12345",
    "hep-th/9901001", "https://arxiv.org/abs/hep-th/9901001", "２４０１.１２３４５",
)


@pytest.mark.parametrize("value", INVALID_REFERENCES)
def test_domain_parser_rejects_foreign_substrings_invalid_suffixes_and_legacy_ids(value):
    """Parser tidak mengambil substring dan eksplisit tidak mendukung ID pra-2007."""
    with pytest.raises(ManualArxivError):
        parse_arxiv_reference(value)


@pytest.mark.parametrize("schema", [ManualArxivRequest, ManualArxivPreviewRequest, ManualArxivSubmission])
@pytest.mark.parametrize("value", INVALID_REFERENCES)
def test_all_manual_schemas_share_strict_domain_parser(schema, value):
    """Preview, request publik, dan submission internal menolak bentuk invalid yang sama."""
    payload = {"arxiv_input": value}
    if schema is ManualArxivSubmission:
        payload.update(tenant_id="6a892e6f-4cb0-4bb6-9f99-0b756da85751",
            user_id="34a67f7c-b7eb-4e89-9c44-7877a59934b9", idempotency_key="manual-parser-test")
    with pytest.raises(ValidationError):
        schema.model_validate(payload)


@pytest.mark.parametrize("value", ["0704.0001", "2401.12345v12",
    "https://arxiv.org/pdf/2401.12345v2.pdf?download=true#abstract",
    " https://arxiv.org/abs/2401.12345v2/ "])
def test_supported_modern_id_lengths_versions_and_official_links(value):
    """Dua panjang ID modern dan varian URL resmi tetap diterima secara utuh."""
    assert parse_arxiv_reference(value).identifier in {"0704.0001", "2401.12345"}


@pytest.mark.parametrize(
    "schema",
    [ManualArxivRequest, ManualArxivPreviewRequest, ManualArxivSubmission],
)
@pytest.mark.parametrize(
    "arxiv_input",
    ["2401.12345", "https://arxiv.org/abs/2401.12345v2"],
)
def test_manual_arxiv_schemas_accept_identifiers_and_urls(schema, arxiv_input: str) -> None:
    """Menerima identifier dan URL Arxiv yang valid pada seluruh schema input."""

    payload = {"arxiv_input": arxiv_input}
    if schema is ManualArxivSubmission:
        payload.update(
            tenant_id="6a892e6f-4cb0-4bb6-9f99-0b756da85751",
            user_id="34a67f7c-b7eb-4e89-9c44-7877a59934b9",
            idempotency_key="manual-arxiv-contract-001",
        )

    assert schema.model_validate(payload).arxiv_input == arxiv_input


@pytest.mark.parametrize(
    "schema",
    [ManualArxivRequest, ManualArxivPreviewRequest, ManualArxivSubmission],
)
def test_manual_arxiv_schemas_reject_blank_input(schema) -> None:
    """Menolak input kosong pada seluruh schema meskipun validator memiliki aturan berbeda."""

    payload = {"arxiv_input": " "}
    if schema is ManualArxivSubmission:
        payload.update(
            tenant_id="6a892e6f-4cb0-4bb6-9f99-0b756da85751",
            user_id="34a67f7c-b7eb-4e89-9c44-7877a59934b9",
            idempotency_key="manual-arxiv-contract-002",
        )

    with pytest.raises(ValidationError):
        schema.model_validate(payload)


@pytest.mark.parametrize("schema", [ManualArxivRequest, ManualArxivPreviewRequest])
def test_manual_arxiv_request_schemas_preserve_url_cleanup(schema) -> None:
    """Mempertahankan pembersihan query dan fragmen pada request serta preview."""

    model = schema.model_validate(
        {"arxiv_input": " https://arxiv.org/abs/2401.12345v2?download=true#abstract "}
    )

    assert model.arxiv_input == "https://arxiv.org/abs/2401.12345v2"
