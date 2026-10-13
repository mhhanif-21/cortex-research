"""E2E katalog harian penuh: sepuluh slot, satu teratas per slot, dan filter exclusion."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from compute_worker.domain.arxiv import RawCandidate, SearchOutput
from contracts.arxiv import resolve_catalog_entry

from tests.e2e import seed

JAKARTA = ZoneInfo("Asia/Jakarta")

CATALOG_NAMES = (
    "Artificial Intelligence",
    "Machine Learning",
    "Natural Language Processing",
    "Computer Vision",
    "Information Retrieval",
    "Robotics",
    "Quantum Physics",
    "Astrophysics of Galaxies",
    "Statistics Theory",
    "Applied Physics",
)
CANDIDATES_PER_CATEGORY = 2


def _today() -> date:
    """Mengembalikan tanggal lokal Asia/Jakarta agar daftar harian selaras."""

    return datetime.now(timezone.utc).astimezone(JAKARTA).date()


def _candidate_arxiv_id(category_index: int, candidate_index: int) -> str:
    """Membangun arXiv ID unik dan valid untuk kombinasi kategori dan kandidat."""

    return f"2601.{category_index:02d}{candidate_index:03d}"


def _install_category_candidates(harness, monkeypatch) -> dict[int, list[str]]:
    """Mengganti search_arxiv instance agar tiap kategori mengembalikan ID unik."""

    category_keys: dict[str, int] = {}
    for index, name in enumerate(CATALOG_NAMES):
        entry = resolve_catalog_entry(name)
        assert entry is not None, f"category {name} must map to the system catalog"
        category_keys[entry[0]] = index
    arxiv_ids_by_category = {
        index: [
            _candidate_arxiv_id(index, candidate_index)
            for candidate_index in range(CANDIDATES_PER_CATEGORY)
        ]
        for index in range(len(CATALOG_NAMES))
    }

    async def fake_search_arxiv(request) -> SearchOutput:
        index = category_keys[request.category_key]
        now = datetime.now(timezone.utc)
        candidates = [
            RawCandidate(
                arxiv_id=arxiv_id,
                revision="v1",
                title=f"Catalog paper {arxiv_id}",
                abstract=f"Catalog abstract {arxiv_id}",
                published_at=now,
                source_url=f"https://arxiv.org/abs/{arxiv_id}",
                search_rank=position + 1,
                authors=["Cortex Tester"],
                categories=[request.arxiv_category],
            )
            for position, arxiv_id in enumerate(arxiv_ids_by_category[index])
        ]
        return SearchOutput(
            candidates=candidates, query_hash=request.query_hash, fetched_at=now
        )

    monkeypatch.setattr(harness.discovery_adapter, "search_arxiv", fake_search_arxiv)
    return arxiv_ids_by_category


async def _seed_catalog_scope(harness, monkeypatch):
    """Menyiapkan sepuluh slot aktif beserta adapter kandidat unik per kategori."""

    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_model_routes(harness.pool, tenant_id, user_id)
    await seed.seed_settings(harness.pool, tenant_id, user_id, fetch_time="06:00")
    await seed.seed_daily_slots(harness.pool, tenant_id, user_id, names=CATALOG_NAMES)
    arxiv_ids_by_category = _install_category_candidates(harness, monkeypatch)
    return tenant_id, user_id, arxiv_ids_by_category


async def _run_daily_fetch(harness, tenant_id, user_id) -> int:
    """Menjalankan job daily_fetch dan menuntaskan seluruh job turunannya."""

    local_date = _today().isoformat()
    await seed.enqueue_job(
        harness.pool,
        tenant_id=tenant_id,
        user_id=user_id,
        job_type="daily_fetch",
        business_key=f"daily_fetch:{local_date}",
        payload_ref=f"postgres://daily_fetch/{local_date}",
    )
    return await harness.drain()


def _group_candidates_by_slot(rows: list[Any]) -> dict[Any, list[dict[str, Any]]]:
    """Mengelompokkan baris kandidat discovery berdasarkan topic_slot_id."""

    grouped: dict[Any, list[dict[str, Any]]] = {}
    for row in rows:
        grouped.setdefault(row["topic_slot_id"], []).append(dict(row))
    return grouped


@pytest.mark.asyncio
async def test_ten_active_slots_publish_single_top_candidate_each(harness, monkeypatch):
    """Sepuluh slot aktif menghasilkan tepat satu kandidat teratas per slot dan total sepuluh."""

    tenant_id, user_id, _ = await _seed_catalog_scope(harness, monkeypatch)
    await _run_daily_fetch(harness, tenant_id, user_id)

    async with harness.pool.acquire() as conn:
        daily_list = await conn.fetchrow(
            "SELECT id, status FROM daily_lists WHERE tenant_id=$1 AND user_id=$2 AND local_date=$3",
            tenant_id,
            user_id,
            _today(),
        )
        items = await conn.fetch(
            """SELECT item.topic_slot_id, item.rank, paper.arxiv_id
               FROM daily_list_items item
               JOIN papers paper ON paper.id=item.paper_id
               WHERE item.tenant_id=$1 AND item.user_id=$2
               ORDER BY item.rank""",
            tenant_id,
            user_id,
        )
        candidates = await conn.fetch(
            """SELECT topic_slot_id, arxiv_id, search_rank
               FROM daily_discovery_candidates
               WHERE tenant_id=$1 AND user_id=$2""",
            tenant_id,
            user_id,
        )

    assert daily_list is not None and daily_list["status"] == "active"
    assert len(items) == len(CATALOG_NAMES)
    assert len({item["topic_slot_id"] for item in items}) == len(CATALOG_NAMES)

    grouped = _group_candidates_by_slot(candidates)
    assert len(grouped) == len(CATALOG_NAMES)
    assert all(
        len(group) == CANDIDATES_PER_CATEGORY for group in grouped.values()
    )

    for item in items:
        group = grouped[item["topic_slot_id"]]
        top_candidate = min(group, key=lambda candidate: candidate["search_rank"])
        assert top_candidate["search_rank"] == 1
        assert item["arxiv_id"] == top_candidate["arxiv_id"]


@pytest.mark.asyncio
async def test_excluded_candidate_is_skipped_and_next_candidate_selected(harness, monkeypatch):
    """Kandidat ter-exclude dilewati saat fetch dan kandidat berikutnya dari slot yang sama terpilih."""

    tenant_id, user_id, arxiv_ids_by_category = await _seed_catalog_scope(harness, monkeypatch)
    excluded_arxiv_id = arxiv_ids_by_category[0][0]
    replacement_arxiv_id = arxiv_ids_by_category[0][1]

    excluded_paper_ids = await seed.seed_papers(
        harness.pool, tenant_id, user_id, (excluded_arxiv_id,), status="offered"
    )
    async with harness.pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO exclusions (id, tenant_id, user_id, paper_id, reason)
               VALUES ($1, $2, $3, $4, 'user_rejected')""",
            uuid4(),
            tenant_id,
            user_id,
            excluded_paper_ids[0],
        )

    await _run_daily_fetch(harness, tenant_id, user_id)

    async with harness.pool.acquire() as conn:
        daily_list = await conn.fetchrow(
            "SELECT id, status FROM daily_lists WHERE tenant_id=$1 AND user_id=$2 AND local_date=$3",
            tenant_id,
            user_id,
            _today(),
        )
        items = await conn.fetch(
            """SELECT item.topic_slot_id, item.rank, paper.arxiv_id
               FROM daily_list_items item
               JOIN papers paper ON paper.id=item.paper_id
               WHERE item.tenant_id=$1 AND item.user_id=$2
               ORDER BY item.rank""",
            tenant_id,
            user_id,
        )
        stored_candidates = await conn.fetch(
            """SELECT topic_slot_id, arxiv_id, search_rank
               FROM daily_discovery_candidates
               WHERE tenant_id=$1 AND user_id=$2""",
            tenant_id,
            user_id,
        )

    assert daily_list is not None and daily_list["status"] == "active"
    assert len(items) == len(CATALOG_NAMES)
    assert len({item["topic_slot_id"] for item in items}) == len(CATALOG_NAMES)

    stored_arxiv_ids = {row["arxiv_id"] for row in stored_candidates}
    selected_arxiv_ids = {item["arxiv_id"] for item in items}
    assert excluded_arxiv_id not in stored_arxiv_ids
    assert excluded_arxiv_id not in selected_arxiv_ids
    assert replacement_arxiv_id in selected_arxiv_ids

    replacement_rows = [
        row for row in stored_candidates if row["arxiv_id"] == replacement_arxiv_id
    ]
    assert len(replacement_rows) == 1
    assert replacement_rows[0]["search_rank"] == 2
    replacement_slot_id = replacement_rows[0]["topic_slot_id"]
    slot_items = [item for item in items if item["topic_slot_id"] == replacement_slot_id]
    assert len(slot_items) == 1
    assert slot_items[0]["arxiv_id"] == replacement_arxiv_id
