"""Handler pengalihan dan parser bukti struktur HTML full-text."""

from __future__ import annotations

from html.parser import HTMLParser
from urllib.request import HTTPRedirectHandler, Request


class _NoRedirectHandler(HTTPRedirectHandler):
    """Mengekspos pengalihan ke acquirer agar setiap target divalidasi dahulu."""

    def redirect_request(
        self,
        request: Request,
        fp: object,
        code: int,
        msg: str,
        headers: object,
        newurl: str,
    ) -> None:
        """Menerapkan kebijakan redirect HTTP pada boundary akuisisi sumber arXiv."""
        del request, fp, code, msg, headers, newurl
        return None


class _FullTextEvidenceParser(HTMLParser):
    """Mengumpulkan hanya bukti struktural minimal; parsing detail ada di Batch 3."""

    def __init__(self) -> None:
        """Menginisialisasi koleksi dan state internal _FullTextEvidenceParser untuk satu instance."""
        super().__init__(convert_charrefs=True)
        self.has_html = False
        self.has_body = False
        self.has_article = False
        self.has_document_class = False
        self.heading_count = 0
        self.text_characters = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Memproses tag pembuka HTML untuk memperbarui state parser paper."""
        normalized_tag = tag.lower()
        if normalized_tag == "html":
            self.has_html = True
        elif normalized_tag == "body":
            self.has_body = True
        elif normalized_tag == "article":
            self.has_article = True
        elif normalized_tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self.heading_count += 1

        attributes = {name.lower(): value or "" for name, value in attrs}
        classes = attributes.get("class", "").lower()
        if "ltx_document" in classes or "ltx_page_main" in classes:
            self.has_document_class = True

    def handle_data(self, data: str) -> None:
        """Mengumpulkan teks HTML sesuai posisi dan state parser paper saat ini."""
        self.text_characters += len(data.strip())
