"""Fondasi PAPER_TEXT produksi untuk seluruh format keluaran.

Modul ini menyusun teks paper dari model `NormalizedPaper` yang sudah bersih
dari References dan menempelkan teks tabel reportable secara deterministik.
"""

from __future__ import annotations

from collections.abc import Sequence

from compute_worker.service.html_paper_normalizer_models import (
    NormalizedPaper,
    VisualRecord,
)

PAPER_TEXT_TABLE_HEADING = "TABEL ASLI (dari HTML sumber)"
DEFAULT_LANGUAGE = "Indonesian"
SYSTEM_PROMPT_TEMPLATE = """You are a careful research-paper extraction assistant.
Rules:
1. Use ONLY the text I give you. Never use outside knowledge about the paper.
2. Copy numbers, names, and labels EXACTLY as written (keep decimal points as in the paper). Never round, convert, or compute new numbers unless asked.
3. If something is not in the text, write "NOT STATED". Do not guess.
4. Keep the authors' claims separate from your own opinions. Your own opinions must be labeled "[MY NOTE]".
5. Follow the requested output format exactly. No text before or after it.
6. Write in {{LANG}} (default: Indonesian). Keep technical terms, model names, dataset names, and metric names in original English."""


def format_system_instruction(language: str = DEFAULT_LANGUAGE) -> str:
    """Membangun system prompt format sesuai aturan skema keluaran terbaru."""

    return SYSTEM_PROMPT_TEMPLATE.replace("{{LANG}}", language)


def _section_block(paper: NormalizedPaper) -> str:
    """Menyusun heading dan teks langsung setiap bagian reportable."""

    blocks: list[str] = []
    for section in paper.reportable_outline:
        heading = section.heading.strip()
        if heading:
            blocks.append(f"## {heading}")
        text = section.direct_text.strip()
        if text:
            blocks.append(text)
    return "\n\n".join(blocks).strip()


def _render_tables(visuals: Sequence[VisualRecord]) -> str:
    """Merender tabel reportable menjadi teks prompt bernomor dan bercaption."""

    blocks: list[str] = []
    for index, visual in enumerate((item for item in visuals if item.kind == "table"), start=1):
        caption = visual.caption.strip()
        header = f"TABLE {index}: {caption}" if caption else f"TABLE {index}"
        lines = [header]
        for row in visual.table_rows:
            cells = " | ".join(cell.replace("|", "\\|") for cell in row)
            lines.append(f"| {cells} |")
        blocks.append("\n".join(lines))
    if not blocks:
        return ""
    return "\n\n".join(blocks) + "\n"


def build_paper_text(paper: NormalizedPaper) -> tuple[str, str]:
    """Menyusun PAPER_TEXT lengkap dengan tabel reportable dan mengembalikan teks tabelnya."""

    body = _section_block(paper)
    table_text = _render_tables(paper.visual_manifest)
    if table_text:
        body = f"{body}\n\n## {PAPER_TEXT_TABLE_HEADING}\n{table_text}"
    return body.strip() + "\n", table_text


__all__ = [
    "DEFAULT_LANGUAGE",
    "PAPER_TEXT_TABLE_HEADING",
    "build_paper_text",
    "format_system_instruction",
]
