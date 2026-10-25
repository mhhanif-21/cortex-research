"""Konstanta bersama dan kebijakan allowlist HTTPS untuk adapter Arxiv live."""

from __future__ import annotations

import re
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener


DEFAULT_ARXIV_API_URL = "https://export.arxiv.org/api/query"
ALLOWED_ARXIV_HOSTS = frozenset({"arxiv.org", "export.arxiv.org"})
DEFAULT_USER_AGENT = "cortex-research/0.1 (Arxiv API client)"
MAX_RESULTS = 10
DEFAULT_MAX_PDF_BYTES = 20 * 1024 * 1024
DEFAULT_MAX_TEXT_CHARACTERS = 2_000_000
MAX_METADATA_BYTES = 2 * 1024 * 1024
EXTRACTOR_VERSION = "pdf-text.v1"
ARTIFACT_VERSION = "s5a-t06-v2"
ATOM_NAMESPACE = "http://www.w3.org/2005/Atom"
ARXIV_NAMESPACE = "http://arxiv.org/schemas/atom"
_ARXIV_ID_PATTERN = re.compile(r"(?P<id>\d{4}\.\d{4,5})(?P<revision>v\d+)$")
_ARXIV_ID_ONLY_PATTERN = re.compile(r"\d{4}\.\d{4,5}")


def _is_allowlisted_https_url(value: str) -> bool:
    """Mengembalikan apakah URL memenuhi batas HTTPS/domain IC-ARXIV."""

    try:
        parsed = urlsplit(value)
    except ValueError:
        return False
    return (
        parsed.scheme.lower() == "https"
        and (parsed.hostname or "").lower() in ALLOWED_ARXIV_HOSTS
    )


class _AllowlistedRedirectHandler(HTTPRedirectHandler):
    """Menolak pengalihan di luar batas HTTPS Arxiv yang disetujui."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        """Menerapkan kebijakan redirect HTTP pada boundary akuisisi sumber arXiv."""
        if not _is_allowlisted_https_url(newurl):
            raise URLError("redirect target is outside the Arxiv HTTPS allowlist")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _default_opener():
    """Membuat opener produksi dengan kebijakan pengalihan khusus Arxiv."""

    return build_opener(_AllowlistedRedirectHandler()).open
