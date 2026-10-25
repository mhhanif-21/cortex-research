"""Tests for unified arXiv domain contract and helper methods."""

import pytest
from datetime import datetime, timezone
from contracts.arxiv import (
    ALLOWED_CATEGORIES,
    ArxivLiveMetadataAdapter,
    ArxivMetadata,
    ArxivNotFoundError,
    ArxivReference,
    ManualArxivError,
    WithdrawnConfirmationRequired,
    parse_arxiv_reference,
)


def test_allowed_categories_taxonomy():
    """Verify canonical categories exist and have valid display name and arXiv tag."""
    expected_keys = {
        "ai",
        "machine-learning",
        "nlp",
        "computer-vision",
        "information-retrieval",
        "statistical-ml",
    }
    assert expected_keys < set(ALLOWED_CATEGORIES.keys())
    for key, (display_name, arxiv_code) in ALLOWED_CATEGORIES.items():
        assert isinstance(display_name, str) and len(display_name) > 0
        assert isinstance(arxiv_code, str) and arxiv_code.strip()


def test_parse_arxiv_reference_valid_formats():
    """Verify parsing for arXiv IDs, URLs, versions, query parameters, and fragments."""
    # Plain ID
    ref1 = parse_arxiv_reference("2401.12345")
    assert ref1.identifier == "2401.12345"
    assert ref1.revision is None

    # ID with revision
    ref2 = parse_arxiv_reference("2401.12345v2")
    assert ref2.identifier == "2401.12345"
    assert ref2.revision == "v2"

    # Full abs URL
    ref3 = parse_arxiv_reference("https://arxiv.org/abs/2305.18290v1")
    assert ref3.identifier == "2305.18290"
    assert ref3.revision == "v1"

    # Full pdf URL with query params
    ref4 = parse_arxiv_reference("https://arxiv.org/pdf/2305.18290v2.pdf?download=true")
    assert ref4.identifier == "2305.18290"
    assert ref4.revision == "v2"

    # URL with trailing slash and hash
    ref5 = parse_arxiv_reference("https://arxiv.org/abs/1706.03762/#abstract")
    assert ref5.identifier == "1706.03762"
    assert ref5.revision is None


def test_parse_arxiv_reference_invalid():
    """Verify invalid arXiv input raises ManualArxivError."""
    with pytest.raises(ManualArxivError, match="arxiv_input must be an Arxiv ID"):
        parse_arxiv_reference("not-a-valid-arxiv-id")


def test_arxiv_metadata_immutability():
    """Verify ArxivMetadata dataclass attributes and frozen property."""
    now = datetime.now(timezone.utc)
    meta = ArxivMetadata(
        identifier="2401.12345",
        revision="v1",
        title="Sample Title",
        abstract_en="Sample Abstract",
        authors=["Author One", "Author Two"],
        published_at=now,
        withdrawn=False,
    )
    assert meta.identifier == "2401.12345"
    assert meta.withdrawn is False
    with pytest.raises(AttributeError):
        meta.title = "New Title"  # type: ignore[misc]


def test_adapter_html_availability_check():
    """Verify ArxivLiveMetadataAdapter provides HTML check capabilities."""
    adapter = ArxivLiveMetadataAdapter()
    assert hasattr(adapter, "check_html_availability")
    assert callable(adapter.check_html_availability)
