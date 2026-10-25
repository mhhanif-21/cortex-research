"""Regresi resolver katalog yang sama untuk tampilan, seleksi, dan pencarian."""

import pytest
import yaml
from pathlib import Path

from contracts.arxiv import ARXIV_TAXONOMY, ArxivCategoryGroup, ArxivSubcategory
from contracts.arxiv_catalog import resolve_category_metadata
from core_service.infrastructure.custom_search_runtime import (
    CustomSearchService, InvalidCategoryError, resolve_search_categories,
)


def test_catalog_and_manual_openapi_match_public_models_and_routes():
    """Memastikan kontrak kategori dan input manual memuat field publik serta status aktual."""
    from contracts.api.v1 import manual_arxiv, settings
    from core_service.app import create_app

    spec = yaml.safe_load((Path(__file__).resolve().parents[2] / "contracts/openapi/core-v1.yaml").read_text())
    schemas = spec["components"]["schemas"]
    names = {
        settings: ("CategoryCatalog", "CategoryCatalogGroup", "CategoryCatalogSubcategory", "CategorySelectionReplace"),
        manual_arxiv: ("ManualArxivRequest", "ManualArxivPreviewRequest", "ManualArxivPreviewResponse", "ManualArxivVersionOption"),
    }
    for module, model_names in names.items():
        for name in model_names:
            model = getattr(module, name)
            assert set(model.model_fields) == set(schemas[name]["properties"])
            assert {key for key, field in model.model_fields.items() if field.is_required()} == set(schemas[name]["required"])
    actual = create_app().openapi()["paths"]
    for path, method, status in (
        ("/v1/settings/categories/catalog", "get", "200"),
        ("/v1/settings/categories/selection", "put", "204"),
        ("/v1/papers/preview", "post", "200"),
        ("/v1/papers/manual", "post", "202"),
    ):
        assert status in actual[path][method]["responses"]
        assert status in spec["paths"][path][method]["responses"]
    parameters = spec["paths"]["/v1/papers/manual"]["post"]["parameters"]
    assert parameters[0]["name"] == "X-Idempotency-Key"
    assert parameters[0]["required"] is True


def test_every_offered_category_resolves_by_key_code_and_display_name():
    """Seluruh key dan kode katalog kurasi dapat diproses tanpa allowlist enam kategori."""
    for group in ARXIV_TAXONOMY:
        for category in group.subcategories:
            expected = [(category.key, category.name, category.arxiv_category)]
            assert resolve_search_categories(category.key, ARXIV_TAXONOMY) == expected
            assert resolve_search_categories(category.arxiv_category, ARXIV_TAXONOMY) == expected
    for code in ("cs.RO", "math.NT", "physics.optics", "stat.TH", "quant-ph"):
        assert resolve_search_categories(code, ARXIV_TAXONOMY)[0][2] == code


def test_aliases_and_duplicates_share_canonical_identity_and_stable_order():
    """Alias, nama, key, dan kode yang sama hanya menghasilkan satu pencarian upstream."""
    assert resolve_search_categories(" RAG, cs.IR, Information Retrieval, ai, Agentic AI ") == [
        ("information-retrieval", "Information Retrieval", "cs.IR"),
        ("ai", "Artificial Intelligence", "cs.AI"),
    ]


def test_new_catalog_snapshot_drives_resolution_and_persisted_worker_identity():
    """Kategori baru diterima melalui snapshot live tanpa mengubah konstanta atau worker."""
    category = ArxivSubcategory("cs-fx", "Future Category", "cs.FX", "computer-science")
    groups = (ArxivCategoryGroup("computer-science", "Computer Science", (category,)),)
    assert resolve_search_categories("cs-fx, cs.FX", groups) == [
        ("cs-fx", "Future Category", "cs.FX"),
    ]
    assert resolve_category_metadata("Future Category", "system:cs-fx:cs.FX") == (
        "cs-fx", "Future Category", "cs.FX",
    )
    with pytest.raises(InvalidCategoryError):
        resolve_search_categories("cs-fx")
    assert resolve_category_metadata("Unknown", "system:../wrong:cs.FX") is None
    assert resolve_category_metadata("Unknown", "system:cs-fx:cs.FX OR all:*") is None


class _UntouchedRepository:
    """Mencatat apakah input invalid sempat memulai mutasi sesi."""

    def __init__(self):
        """Membentuk pencatat side effect sebelum validasi kategori."""
        self.calls = 0

    async def expire_stale_sessions(self, *_args):
        """Menghitung efek pertama yang tidak boleh dicapai input invalid."""
        self.calls += 1


@pytest.mark.asyncio
@pytest.mark.parametrize("value", ["", " ", ",ai", "ai,", "ai,,nlp", "unknown", "ai,unknown"])
async def test_invalid_categories_fail_before_any_session_mutation(value):
    """Segmen kosong atau unknown ditolak sebelum sesi lama maupun baru diubah."""
    repository = _UntouchedRepository()
    service = CustomSearchService(repository, object())
    with pytest.raises(InvalidCategoryError):
        await service.search(tenant_id="unused", user_id="unused", category_key=value, max_results=5)
    assert repository.calls == 0
