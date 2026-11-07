"""Regresi kontrak dokumen dinamis dan adaptasi Markdown format bawaan."""

import pytest
from pydantic import ValidationError
from contracts.report_document import FigureBlock, ReportDocument
from contracts.report_document_markdown import document_from_markdown, document_markdown


def test_builtin_and_custom_formats_share_sections_and_typed_blocks():
    """Format baru tidak memerlukan penambahan model bagian atau skema database."""
    markdown = "# Paper\n\n## Evidence\n\nPenjelasan hasil.\n\n| Metric | Value |\n| --- | --- |\n| Accuracy | 1.25 |\n\n![Architecture](/v1/reports/abc/assets/def)"
    legacy = document_from_markdown(markdown, title="Paper", format_key="prose_summary_v1", source_identifier="1706.03762v7")
    custom = ReportDocument.model_validate(legacy.model_dump() | {"format_key": "user-format", "format_revision": 3})
    assert [block.type for block in custom.sections[0].blocks] == ["paragraph", "table", "figure"]
    assert custom.sections[0].blocks[1].rows[1] == ["Accuracy", "1.25"]
    assert "1.25" in document_markdown(custom)


@pytest.mark.parametrize("path", ["https://external.example/image", "//external.example", "/v1/../private", "/v1/assets/id?token=secret"])
def test_document_rejects_uncontrolled_asset_paths(path):
    """Blok gambar tidak menerima host asing, traversal atau query credential."""
    with pytest.raises(ValidationError):
        FigureBlock(asset_path=path)
