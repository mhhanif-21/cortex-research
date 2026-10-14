"""Pengujian validasi referensi Arxiv pada seluruh schema input manual."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from contracts.api.v1.manual_arxiv import (
    ManualArxivPreviewRequest,
    ManualArxivRequest,
    ManualArxivSubmission,
)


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
