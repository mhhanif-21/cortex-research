"""Verifikasi istilah filter Library berasal dari katalog arXiv sebenarnya."""

from contracts.arxiv_library_categories import library_category_terms


def test_library_groups_cover_subcategories_and_physics_archives():
    """Grup mencakup subkategori yang benar tanpa menggandakan istilah."""
    terms = library_category_terms("Computer Science")
    assert "cs.se" in terms and "software engineering" in terms
    assert len(terms) == len(set(terms))
    assert "hep-th" in library_category_terms("physics")
    assert "stat.ml" in library_category_terms("Statistics")


def test_library_groups_do_not_guess_unknown_metadata():
    """Input kosong dan kelompok tidak dikenal tidak diberi kategori buatan."""
    assert library_category_terms("") == ()
    assert library_category_terms("unknown.X") == ()
