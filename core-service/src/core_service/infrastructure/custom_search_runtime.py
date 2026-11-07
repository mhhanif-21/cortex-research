"""Runtime pencarian kustom produksi: penemuan arXiv sesuai permintaan per kategori."""
from __future__ import annotations

import asyncio
from typing import Any
from uuid import UUID, uuid4

from contracts.api.v1.custom_search import (
    CustomSearchCandidate,
    CustomSearchCategory,
    CustomSearchGenerateResponse,
    CustomSearchResponse,
)
from contracts.arxiv import ALLOWED_CATEGORIES, ArxivLiveMetadataAdapter, resolve_catalog_entry
from contracts.arxiv_catalog import ArxivCategoryGroup
from core_service.infrastructure.category_catalog_runtime import load_arxiv_catalog
from core_service.infrastructure.custom_search_errors import (
    CustomSearchError,
    CustomSearchQuotaError,
    InvalidCategoryError,
    NoResultsError,
)
from core_service.infrastructure.custom_search_repository import AsyncpgCustomSearchRepository


def resolve_search_categories(
    category_key: str, groups: tuple[ArxivCategoryGroup, ...] | None = None,
) -> list[tuple[str, str, str]]:
    """Mengurai dan memvalidasi kategori dipisah koma menjadi key, nama, dan kode arxiv."""

    entries: list[tuple[str, str, str]] = []
    for part in category_key.split(","):
        key = part.strip()
        if not key:
            raise InvalidCategoryError("category_key tidak boleh memuat segmen kosong.")
        entry = resolve_catalog_entry(key, groups)
        if entry is None:
            raise InvalidCategoryError(f"Kategori '{key}' tidak dikenali.")
        if all(existing[0] != entry[0] for existing in entries):
            entries.append(entry)
    return entries


class CustomSearchService:
    """Orkestrasi penemuan kategori, penyaringan exclusion, dan enqueue laporan."""

    def __init__(self, repository: AsyncpgCustomSearchRepository, adapter: ArxivLiveMetadataAdapter) -> None:
        """Mengikat repository, adapter untuk operasi CustomSearchService."""
        self._repository = repository
        self._adapter = adapter

    async def search(
        self, *, tenant_id: str, user_id: str, category_key: str, max_results: int,
        studio_room_id: UUID | None = None,
    ) -> CustomSearchResponse:
        """Menemukan kandidat untuk satu atau beberapa kategori dan menyimpan sesi."""

        groups, _ = await load_arxiv_catalog()
        categories = resolve_search_categories(category_key, groups)
        if studio_room_id is None:
            await self._repository.expire_stale_sessions(tenant_id, user_id)

        # Gabungkan hasil lintas kategori secara stabil lalu deduplikasi arxiv_id.
        metadata_list: list[Any] = []
        seen_ids: set[str] = set()
        for _key, _name, arxiv_category in categories:
            fetched = await self._adapter.search_by_category(arxiv_category, max_results=30)
            for metadata in fetched:
                if metadata.identifier not in seen_ids:
                    seen_ids.add(metadata.identifier)
                    metadata_list.append(metadata)

        arxiv_ids = [m.identifier for m in metadata_list]
        excluded_ids = (await self._repository.filter_candidates(tenant_id, user_id, arxiv_ids)
                        if studio_room_id is None else set())

        total_found = len(metadata_list)
        total_excluded = 0
        total_no_html = 0

        valid_metadata = []
        for m in metadata_list:
            if m.identifier in excluded_ids:
                total_excluded += 1
                continue
            valid_metadata.append(m)

        if valid_metadata and hasattr(self._adapter, "check_html_availability"):
            sem = asyncio.Semaphore(10)

            async def _check_candidate(m: Any) -> tuple[bool, str | None]:
                """Memeriksa ketersediaan dan kepemilikan kandidat sebelum keputusan pencarian."""
                async with sem:
                    return await self._adapter.check_html_availability(m.identifier, m.revision)

            check_tasks = [_check_candidate(m) for m in valid_metadata]
            html_results = await asyncio.gather(*check_tasks, return_exceptions=True)
        else:
            html_results = [(True, "native_arxiv_html")] * len(valid_metadata)

        candidate_dicts: list[dict] = []
        for m, res in zip(valid_metadata, html_results):
            has_html = isinstance(res, tuple) and res[0]
            if not has_html:
                total_no_html += 1
                continue
            if len(candidate_dicts) >= max_results:
                break
            candidate_dicts.append({
                "candidate_id": uuid4(),
                "arxiv_id": m.identifier,
                "revision": m.revision,
                "title": m.title,
                "authors": m.authors,
                "abstract_en": m.abstract_en,
                "published_at": m.published_at,
                "source_url": f"https://arxiv.org/abs/{m.identifier}{m.revision}",
            })

        from .translator import translate_abstracts
        abstract_texts = [c["abstract_en"] for c in candidate_dicts]
        translated_abstracts = await translate_abstracts(abstract_texts)
        for c, t in zip(candidate_dicts, translated_abstracts):
            c["abstract_id"] = t

        # Sesi kosong tetap dipersist agar session_id nyata dan dapat dipakai generate.
        session_id = uuid4()
        joined_key = ", ".join(key for key, _name, _cat in categories)
        joined_name = ", ".join(name for _key, name, _cat in categories)
        await self._repository.save_session_and_candidates(
            tenant_id=tenant_id, user_id=user_id,
            session_id=session_id, category_key=joined_key,
            category_name=joined_name, max_results=max_results,
            candidates=candidate_dicts,
            **({"studio_room_id": studio_room_id} if studio_room_id is not None else {}),
        )

        contract_candidates = [
            CustomSearchCandidate(
                candidate_id=c["candidate_id"],
                arxiv_id=c["arxiv_id"],
                revision=c["revision"],
                title=c["title"],
                authors=c["authors"],
                abstract_en=c["abstract_en"],
                abstract_id=c.get("abstract_id"),
                published_at=c["published_at"],
                source_url=c["source_url"],
                search_rank=rank,
            )
            for rank, c in enumerate(candidate_dicts, start=1)
        ]

        return CustomSearchResponse(
            session_id=session_id,
            category_key=joined_key,
            category_name=joined_name,
            categories=[
                CustomSearchCategory(category_key=key, category_name=name)
                for key, name, _cat in categories
            ],
            candidates=contract_candidates,
            total_found=total_found,
            total_excluded=total_excluded,
            total_no_html=total_no_html,
        )

    async def generate(
        self,
        *,
        tenant_id: str,
        user_id: str,
        session_id: UUID,
        selected_candidate_ids: list[UUID],
        pipeline_version: str | None,
        correlation_id: UUID,
        idempotency_key: str,
        format_id: UUID | None = None, format_revision: int | None = None,
    ) -> CustomSearchGenerateResponse:
        """Membuat job laporan untuk kandidat terpilih dari satu sesi pencarian."""

        gen, skip, papers = await self._repository.generate_reports(
            tenant_id=tenant_id, user_id=user_id,
            session_id=session_id, selected_candidate_ids=selected_candidate_ids,
            pipeline_version=pipeline_version,
            correlation_id=correlation_id, idempotency_key=idempotency_key,
            **({"format_id": format_id, "format_revision": format_revision} if format_id else {}),
        )
        return CustomSearchGenerateResponse(
            generated_count=gen,
            skipped_count=skip,
            generated_papers=papers,
        )


__all__ = [
    "ALLOWED_CATEGORIES",
    "AsyncpgCustomSearchRepository",
    "CustomSearchError",
    "CustomSearchQuotaError",
    "CustomSearchService",
    "InvalidCategoryError",
    "NoResultsError",
    "resolve_search_categories",
]
