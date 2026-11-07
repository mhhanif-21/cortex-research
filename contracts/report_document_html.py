"""Renderer HTML aman untuk blok dokumen laporan bersama."""

from html import escape
from contracts.report_document import ReportDocument


def document_html(document: ReportDocument) -> str:
    """Merender teks dan endpoint aset tervalidasi tanpa mengeksekusi markup model."""
    parts = ["<article><h1>" + escape(document.title) + "</h1>"]
    for section in document.sections:
        parts.append("<section><h2>" + escape(section.title) + "</h2>")
        for block in section.blocks:
            if block.type == "paragraph":
                parts.append("<p>" + escape(block.text) + "</p>")
            elif block.type == "table":
                parts.append("<figure><table>")
                for row in block.rows:
                    parts.append("<tr>" + "".join("<td>" + escape(cell) + "</td>" for cell in row) + "</tr>")
                parts.append("</table><figcaption>" + escape(block.caption) + "</figcaption></figure>")
            else:
                parts.append('<figure><img src="' + escape(block.asset_path, quote=True) + '" alt="' + escape(block.caption, quote=True) + '">')
                parts.append("<figcaption>" + escape(block.caption) + "</figcaption></figure>")
        parts.append("</section>")
    return "".join(parts) + "</article>"
