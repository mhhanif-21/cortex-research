"""Production custom search runtime, on-demand Arxiv discovery by category."""
from __future__ import annotations

import asyncio
from typing import Any
from uuid import UUID, uuid4

from contracts.api.v1.custom_search import (
    CustomSearchCandidate,
    CustomSearchGenerateResponse,
    CustomSearchResponse,
)
from contracts.arxiv import ALLOWED_CATEGORIES, ArxivLiveMetadataAdapter
from core_service.infrastructure.custom_search_errors import (
    CustomSearchError,
    InvalidCategoryError,
    NoResultsError,
)
from core_service.infrastructure.custom_search_repository import AsyncpgCustomSearchRepository


class CustomSearchService:
    """Orchestrate category discovery, exclusion filtering, and report enqueueing."""

    def __init__(self, repository: AsyncpgCustomSearchRepository, adapter: ArxivLiveMetadataAdapter) -> None:
        self._repository = repository
        self._adapter = adapter

    async def search(
        self, *, tenant_id: str, user_id: str, category_key: str, max_results: int,
    ) -> CustomSearchResponse:
        """Discover candidates for one category and persist the session scope."""
        if category_key not in ALLOWED_CATEGORIES:
            raise InvalidCategoryError(f"Kategori '{category_key}' tidak dikenali.")

        category_name, arxiv_cat = ALLOWED_CATEGORIES[category_key]

        # Ambil 3x kebutuhan untuk mengompensasi penyaringan kandidat.
        metadata_list = await self._adapter.search_by_category(arxiv_cat, max_results=30)

        arxiv_ids = [m.identifier for m in metadata_list]
        excluded_ids = await self._repository.filter_candidates(tenant_id, user_id, arxiv_ids)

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

        session_id = uuid4()
        if candidate_dicts:
            await self._repository.save_session_and_candidates(
                tenant_id=tenant_id, user_id=user_id,
                session_id=session_id, category_key=category_key,
                category_name=category_name, max_results=max_results,
                candidates=candidate_dicts,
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
            category_key=category_key,
            category_name=category_name,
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
    ) -> CustomSearchGenerateResponse:
        """Generate report jobs for the selected candidates of one session."""
        gen, skip, papers = await self._repository.generate_reports(
            tenant_id=tenant_id, user_id=user_id,
            session_id=session_id, selected_candidate_ids=selected_candidate_ids,
            pipeline_version=pipeline_version,
            correlation_id=correlation_id, idempotency_key=idempotency_key,
        )
        return CustomSearchGenerateResponse(
            generated_count=gen,
            skipped_count=skip,
            generated_papers=papers,
        )


__all__ = [
    "AsyncpgCustomSearchRepository",
    "CustomSearchError",
    "CustomSearchService",
    "InvalidCategoryError",
    "NoResultsError",
]
