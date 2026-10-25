"""Model data dan helper deterministik untuk normalisasi HTML paper."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Literal
from urllib.parse import urljoin, urlsplit


SectionKind = Literal["content_section", "container_only"]
VisualKind = Literal["figure", "table"]

_VOID_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)
_SKIP_TAGS = frozenset(
    {
        "script",
        "style",
        "noscript",
        "template",
        "iframe",
        "object",
        "embed",
        "nav",
        "footer",
        "header",
    }
)
_APPENDIX_PATTERN = re.compile(r"^(appendix|appendices)(?:\b|\s|:)", re.IGNORECASE)
_SUPPLEMENTARY_TITLES = frozenset(
    {
        "supplementary material",
        "supplementary materials",
        "supplementary information",
        "supporting information",
        "online appendix",
    }
)


class HtmlNormalizationError(ValueError):
    """Raised when a previously acquired document cannot form a safe source model."""


@dataclass(frozen=True)
class SourcePosition:
    """One source position from HTMLParser's one-based line/zero-based column."""

    line: int
    column: int


@dataclass(frozen=True)
class AssetReference:
    """An inert, validated asset reference; the normalizer never downloads it."""

    source_path: str
    asset_url: str | None
    status: Literal[
        "approved",
        "missing",
        "unsafe_scheme",
        "untrusted_host",
        "unsafe_url",
    ]


@dataclass(frozen=True)
class FormulaRecord:
    """A source formula with its owning section and location."""

    formula_id: str
    latex: str
    source_section_id: str
    source_order: int
    source_position: SourcePosition


@dataclass(frozen=True)
class VisualRecord:
    """A figure/table and its source-grounded context."""

    visual_id: str
    kind: VisualKind
    source_section_id: str
    source_order: int
    caption: str
    assets: tuple[AssetReference, ...]
    table_rows: tuple[tuple[str, ...], ...]
    has_inline_svg: bool
    source_position: SourcePosition
    page_number: int | None = None
    source_hash: str | None = None
    asset_hash: str | None = None
    mime_type: str | None = None
    asset_status: Literal["available", "pending_durable_delivery"] = "available"
    asset_id: str | None = None
    # Bytes exist only for the active Worker invocation.  Persistence removes
    # this field from the canonical JSON artifact after Storage accepts it.
    asset_payload: bytes | None = field(default=None, repr=False, compare=False)


@dataclass(frozen=True)
class SourceSection:
    """One source heading, preserved even when excluded from the report."""

    section_id: str
    heading: str
    source_heading_level: int
    heading_level: int
    parent_section_id: str | None
    source_order: int
    direct_text: str
    kind: SectionKind
    excluded_reason: str | None
    source_position: SourcePosition


@dataclass(frozen=True)
class NormalizedPaper:
    """Versioned deterministic source model consumed by later pipeline batches."""

    schema_id: Literal["normalized-paper"]
    schema_version: Literal["2.0"]
    pipeline_version: Literal["html_single_paper_v2"]
    paper_identifier: str
    title: str
    source_mode: str
    source_url: str
    source_hash: str
    source_outline: tuple[SourceSection, ...]
    reportable_outline: tuple[SourceSection, ...]
    visual_manifest: tuple[VisualRecord, ...]
    all_visuals: tuple[VisualRecord, ...]
    formulas: tuple[FormulaRecord, ...]
    excluded_section_ids: tuple[str, ...]
    source_text: str
    pdf_visual_extraction_status: Literal["not_requested", "complete", "partial", "empty", "failed"] = "not_requested"
    pdf_visual_limitations: tuple[str, ...] = ()


@dataclass
class _SectionBuilder:
    """State sementara judul dan teks satu bagian selama parsing HTML paper."""
    section_id: str
    heading: str
    source_heading_level: int
    heading_level: int
    parent_section_id: str | None
    source_order: int
    source_position: SourcePosition
    direct_parts: list[str]
    visual_count: int = 0


def _normalize_space(value: str) -> str:
    """Menggabungkan whitespace berulang menjadi spasi tunggal pada teks paper."""
    return " ".join(value.split())


def _heading_key(value: str) -> str:
    """Menormalisasi judul bagian untuk pencocokan heading dan aturan pengecualian."""
    return _normalize_space(value).casefold().rstrip(":")


def _direct_exclusion_reason(heading: str) -> str | None:
    """Menentukan alasan bagian HTML harus dikeluarkan dari teks sumber laporan."""
    key = _heading_key(heading)
    if key in {"keywords", "index terms"}:
        return "keyword_metadata"
    if key.startswith("acknowledg"):
        return "acknowledgment"
    if key in {"references", "bibliography"}:
        return "references"
    if _APPENDIX_PATTERN.match(key) or key in _SUPPLEMENTARY_TITLES:
        return "appendix_or_supplementary"
    return None


def _sanitize_asset_url(source_url: str, source_path: str) -> AssetReference:
    """Menormalisasi URL aset dan menolak skema atau lokasi yang tidak didukung."""
    candidate = source_path.strip()
    if not candidate:
        return AssetReference(source_path=source_path, asset_url=None, status="missing")

    try:
        resolved = urljoin(source_url, candidate)
        parsed = urlsplit(resolved)
        source = urlsplit(source_url)
        port = parsed.port
    except ValueError:
        return AssetReference(source_path=source_path, asset_url=None, status="unsafe_url")

    if parsed.scheme != "https":
        return AssetReference(source_path=source_path, asset_url=None, status="unsafe_scheme")
    if (
        parsed.username is not None
        or parsed.password is not None
        or port not in (None, 443)
        or not parsed.hostname
    ):
        return AssetReference(source_path=source_path, asset_url=None, status="unsafe_url")
    if parsed.hostname.casefold() != (source.hostname or "").casefold():
        return AssetReference(source_path=source_path, asset_url=None, status="untrusted_host")
    return AssetReference(source_path=source_path, asset_url=resolved, status="approved")
