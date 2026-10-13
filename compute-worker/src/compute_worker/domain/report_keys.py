"""Helper kanonik identitas paper dari business key job report."""

from __future__ import annotations

from uuid import UUID

from contracts.report_formats import paper_id_from_business_key


def report_paper_id(business_key: object) -> UUID | None:
    """Mengekstrak paper id dari business key report apa pun yang didukung."""

    if business_key is None:
        return None
    try:
        return paper_id_from_business_key(str(business_key))
    except ValueError:
        return None


def require_report_paper_id(business_key: str | None) -> UUID:
    """Mengambil paper id wajib atau melempar ValueError bila key tidak kompatibel."""

    if not business_key:
        raise ValueError("report job has no compatible pipeline-version business key")
    return paper_id_from_business_key(business_key)


__all__ = ["report_paper_id", "require_report_paper_id"]
