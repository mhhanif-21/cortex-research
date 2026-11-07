"""Adapter Markdown kanonik lama ke dokumen laporan bersama tanpa cabang per format."""

import re
from contracts.report_document import ReportDocument, DocumentSection, ParagraphBlock, TableBlock, FigureBlock

_HEADING = re.compile(r"^#{1,6}\s+(.+)$")
_IMAGE = re.compile(r"^!\[([^\]]*)\]\((/v1/[A-Za-z0-9/_-]+|/assets/[0-9a-f]{64}/[0-9a-f]{64})\)$")
_SEPARATOR = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$")


def document_from_markdown(markdown: str, *, title: str, format_key: str,
                           source_identifier: str, revision=1, source_hash=None) -> ReportDocument:
    """Mengonversi seluruh format lama dari hasil Markdown final dengan skema yang sama."""
    sections, blocks, pending = [], [], []
    heading = title
    lines = markdown.splitlines()

    def flush_text():
        """Mempertahankan paragraf lengkap tanpa menjalankan markup sumber."""
        if pending:
            blocks.append(ParagraphBlock(text="\n".join(pending)))
            pending.clear()

    def flush_section():
        """Membuat identitas bagian deterministik dari urutan dokumen final."""
        flush_text()
        if blocks:
            sections.append(DocumentSection(id=f"section_{len(sections) + 1}", title=heading, blocks=list(blocks)))
            blocks.clear()

    index = 0
    while index < len(lines):
        line = lines[index].strip()
        match = _HEADING.match(line)
        image = _IMAGE.match(line)
        if match:
            flush_section()
            heading = match[1]
        elif image:
            flush_text()
            blocks.append(FigureBlock(caption=image[1], asset_path=image[2]))
        elif index + 1 < len(lines) and "|" in line and _SEPARATOR.match(lines[index + 1]):
            flush_text()
            rows = [[cell.strip() for cell in line.strip("|").split("|")]]
            index += 2
            while index < len(lines) and "|" in lines[index] and lines[index].strip():
                rows.append([cell.strip() for cell in lines[index].strip().strip("|").split("|")])
                index += 1
            blocks.append(TableBlock(rows=rows))
            continue
        elif line:
            pending.append(line)
        else:
            flush_text()
        index += 1
    flush_section()
    if not sections:
        raise ValueError("A report document requires non-empty content")
    return ReportDocument(title=title, format_key=format_key, format_revision=revision,
                          source_identifier=source_identifier, source_hash=source_hash, sections=sections)


def document_markdown(document: ReportDocument) -> str:
    """Menyediakan keluaran Markdown kompatibel Reader dari dokumen custom terstruktur."""
    lines = ["# " + document.title]
    for section in document.sections:
        lines.extend(("", "## " + section.title))
        for block in section.blocks:
            lines.append("")
            if block.type == "paragraph":
                lines.append(block.text)
            elif block.type == "figure":
                lines.append(f"![{block.caption.replace(']', '')}]({block.asset_path})")
            else:
                rows = [[cell.replace("|", "\\|").replace("\n", " ") for cell in row] for row in block.rows]
                lines.append("| " + " | ".join(rows[0]) + " |")
                lines.append("| " + " | ".join("---" for _ in rows[0]) + " |")
                lines.extend("| " + " | ".join(row) + " |" for row in rows[1:])
    return "\n".join(lines)
