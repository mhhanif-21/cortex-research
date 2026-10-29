"""Istilah kategori Library yang diturunkan dari taksonomi arXiv kanonik."""

from contracts.arxiv_catalog import ARXIV_TAXONOMY


def library_category_terms(value: str) -> tuple[str, ...]:
    """Mengembalikan kode dan nama katalog untuk grup tanpa menebak input tidak dikenal."""
    group = next((item for item in ARXIV_TAXONOMY if value in (item.key, item.name)), None)
    if group is None:
        return ()
    terms = [group.key, group.name]
    terms.extend(term for sub in group.subcategories for term in (sub.key, sub.name, sub.arxiv_category))
    return tuple(dict.fromkeys(term.casefold() for term in terms))
