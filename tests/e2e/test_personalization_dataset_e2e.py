"""E2E dataset personalisasi: tiga jalur label 1-10 dan penolakan abstrak terjemahan."""

from __future__ import annotations

from datetime import date, datetime, timezone
from hashlib import sha256
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest

from compute_worker.domain.job import Job, JobStatus
from compute_worker.domain.personalization_training import normalize_label_source
from compute_worker.service.inactivity_generation_repository import (
    AsyncpgInactivityRepository,
)
from compute_worker.service.personalization_scoring_embedding import (
    AsyncpgEnglishEmbeddingCache,
    SelfHostedEnglishAbstractEmbedding,
)
from compute_worker.service.personalization_scoring_service import (
    ProxyInterestScoreJobHandler,
)
from compute_worker.service.personalization_scoring_types import (
    PersonalizationCandidate,
)
from compute_worker.service.personalization_training import (
    InsufficientPersonalizationData,
    PersonalizationDatasetBuilder,
)
from compute_worker.service.personalization_training_storage import (
    AsyncpgPersonalizationTrainingRepository,
)

from tests.e2e import fakes, seed

JAKARTA = ZoneInfo("Asia/Jakarta")
PROXY_JOB_TYPE = "triage.proxy_interest_score"


def _today() -> date:
    """Mengembalikan tanggal lokal Asia/Jakarta agar scope pengujian selaras."""

    return datetime.now(timezone.utc).astimezone(JAKARTA).date()


def _build_job(tenant_id: UUID, user_id: UUID, job_type: str = "personalization.embedding") -> Job:
    """Membangun Job valid untuk pemanggilan repositori tanpa antrean."""

    now = datetime.now(timezone.utc)
    return Job(
        job_id=uuid4(),
        tenant_id=tenant_id,
        user_id=user_id,
        job_type=job_type,
        status=JobStatus.RUNNING,
        created_at=now,
        updated_at=now,
    )


def _triage_headers(harness, user_id: UUID, key: str) -> dict[str, str]:
    """Menyusun header triase wajib Idempotency-Key dan X-Correlation-ID."""

    headers = harness.auth_headers(user_id, correlation_id=uuid4())
    headers["Idempotency-Key"] = key
    return headers


async def _register_proxy_handler(harness) -> None:
    """Mendaftarkan handler skor proxy triase pada router worker harness."""

    async def pool_provider():
        return harness.pool

    harness.router.register(
        PROXY_JOB_TYPE, ProxyInterestScoreJobHandler(pool_provider)
    )


async def _prepare_scope(harness, *, training_help: bool = False):
    """Menyiapkan scope pengguna dengan mode pelatihan triase yang diinginkan."""

    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_model_routes(harness.pool, tenant_id, user_id)
    await seed.seed_settings(
        harness.pool,
        tenant_id,
        user_id,
        personalization_config={"training_help": training_help},
    )
    return tenant_id, user_id


async def _release_proxy_jobs(harness, tenant_id: UUID, user_id: UUID) -> None:
    """Memajukan jadwal seluruh job proxy agar dapat diklaim saat drain."""

    async with harness.pool.acquire() as conn:
        await conn.execute(
            """UPDATE job_queue SET next_attempt_at=now()
               WHERE tenant_id=$1 AND user_id=$2 AND job_type=$3""",
            tenant_id,
            user_id,
            PROXY_JOB_TYPE,
        )


@pytest.mark.asyncio
async def test_manual_triage_accept_records_labeled_example(harness):
    """Triase manual dengan skor minat menulis contoh latih berlabel 1-10."""

    tenant_id, user_id = await _prepare_scope(harness, training_help=True)
    pairs = await seed.seed_offered_papers(
        harness.pool, tenant_id, user_id, _today(), ("2601.00001",)
    )
    paper_id, _ = pairs[0]

    response = await harness.core.post(
        f"/v1/papers/{paper_id}/triage",
        json={"action": "accept", "interest_score": 8, "score_source": "manual"},
        headers=_triage_headers(harness, user_id, "dataset-triage-0001"),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["score_source"] == "manual"
    assert body["interest_score"] == 8

    async with harness.pool.acquire() as conn:
        examples = await conn.fetch(
            """SELECT interest_score, label_source FROM training_examples
               WHERE tenant_id=$1 AND user_id=$2 AND paper_revision_id=$3""",
            tenant_id,
            user_id,
            str(paper_id),
        )

    assert len(examples) == 1
    example = examples[0]
    assert example["interest_score"] == 8
    # Triase produksi menulis alias lama 'manual'; kontrak dataset menormalkannya.
    assert normalize_label_source(example["label_source"]) == "triage_manual"


@pytest.mark.asyncio
async def test_custom_search_proxy_job_fills_dataset_example(harness):
    """Custom search menulis contoh latih lalu job proxy mengisi skor 7-10."""

    tenant_id, user_id = await _prepare_scope(harness)
    harness.set_arxiv_adapter(fakes.FakeArxivMetadataAdapter(search_results=2))
    await _register_proxy_handler(harness)

    search = await harness.core.post(
        "/v1/custom-search",
        json={"category_key": "machine-learning", "max_results": 2},
        headers=harness.auth_headers(user_id),
    )
    assert search.status_code == 200, search.text
    body = search.json()
    assert len(body["candidates"]) == 2
    candidate_ids = [candidate["candidate_id"] for candidate in body["candidates"]]

    generate = await harness.core.post(
        f"/v1/custom-search/{body['session_id']}/generate",
        json={"selected_candidate_ids": candidate_ids},
        headers=harness.auth_headers(user_id, idempotency_key="dataset-custom-0001"),
    )
    assert generate.status_code == 200, generate.text
    generated = generate.json()
    assert generated["generated_count"] == 2

    paper_ids = [UUID(item["paper_id"]) for item in generated["generated_papers"]]
    async with harness.pool.acquire() as conn:
        pending_examples = await conn.fetch(
            """SELECT paper_revision_id, interest_score, label_source FROM training_examples
               WHERE tenant_id=$1 AND user_id=$2 AND paper_revision_id = ANY($3::text[])""",
            tenant_id,
            user_id,
            [str(paper_id) for paper_id in paper_ids],
        )
        queued_proxy_jobs = await conn.fetchval(
            "SELECT count(*) FROM job_queue WHERE tenant_id=$1 AND user_id=$2 AND job_type=$3",
            tenant_id,
            user_id,
            PROXY_JOB_TYPE,
        )

    assert len(pending_examples) == 2
    assert all(row["label_source"] == "custom_search" for row in pending_examples)
    assert all(row["interest_score"] is None for row in pending_examples)
    assert queued_proxy_jobs == 2

    await _release_proxy_jobs(harness, tenant_id, user_id)
    await harness.drain()

    async with harness.pool.acquire() as conn:
        scored_examples = await conn.fetch(
            """SELECT interest_score, label_source FROM training_examples
               WHERE tenant_id=$1 AND user_id=$2 AND paper_revision_id = ANY($3::text[])""",
            tenant_id,
            user_id,
            [str(paper_id) for paper_id in paper_ids],
        )
        scored_decisions = await conn.fetch(
            """SELECT interest_score, score_source FROM triage_decisions
               WHERE tenant_id=$1 AND user_id=$2 AND paper_id = ANY($3::uuid[])""",
            tenant_id,
            user_id,
            paper_ids,
        )

    assert len(scored_examples) == 2
    assert all(row["label_source"] == "llm_proxy" for row in scored_examples)
    assert all(7 <= int(row["interest_score"]) <= 10 for row in scored_examples)
    assert len(scored_decisions) == 2
    assert all(row["score_source"] == "llm_proxy" for row in scored_decisions)
    assert all(7 <= int(row["interest_score"]) <= 10 for row in scored_decisions)


@pytest.mark.asyncio
async def test_manual_arxiv_proxy_job_fills_dataset_example(harness):
    """Input manual arXiv menulis contoh latih lalu job proxy mengisi skor 7-10."""

    tenant_id, user_id = await _prepare_scope(harness)
    await _register_proxy_handler(harness)

    submit = await harness.core.post(
        "/v1/papers/manual",
        json={"arxiv_input": "2601.55555", "withdrawn_confirmation": False},
        headers=harness.auth_headers(user_id, idempotency_key="dataset-manual-000001"),
    )
    assert submit.status_code == 202, submit.text
    body = submit.json()
    assert body["outcome"] == "queued"
    paper_id = UUID(body["paper_id"])

    async with harness.pool.acquire() as conn:
        pending_examples = await conn.fetch(
            """SELECT interest_score, label_source FROM training_examples
               WHERE tenant_id=$1 AND user_id=$2 AND paper_revision_id=$3""",
            tenant_id,
            user_id,
            str(paper_id),
        )

    assert len(pending_examples) == 1
    assert pending_examples[0]["label_source"] == "manual_arxiv"
    assert pending_examples[0]["interest_score"] is None

    await _release_proxy_jobs(harness, tenant_id, user_id)
    await harness.drain()

    async with harness.pool.acquire() as conn:
        scored_examples = await conn.fetch(
            """SELECT interest_score, label_source FROM training_examples
               WHERE tenant_id=$1 AND user_id=$2 AND paper_revision_id=$3""",
            tenant_id,
            user_id,
            str(paper_id),
        )
        scored_decision = await conn.fetchrow(
            """SELECT interest_score, score_source FROM triage_decisions
               WHERE tenant_id=$1 AND user_id=$2 AND paper_id=$3""",
            tenant_id,
            user_id,
            paper_id,
        )

    assert len(scored_examples) == 1
    assert scored_examples[0]["label_source"] == "llm_proxy"
    assert 7 <= int(scored_examples[0]["interest_score"]) <= 10
    assert scored_decision is not None
    assert scored_decision["score_source"] == "llm_proxy"
    assert 7 <= int(scored_decision["interest_score"]) <= 10


@pytest.mark.asyncio
async def test_translated_abstract_never_enters_embedding_dataset(harness):
    """Embedding dan dataset selalu memakai hash abstrak Inggris, bukan terjemahan Indonesia."""

    tenant_id, user_id = await _prepare_scope(harness)
    paper_ids = await seed.seed_papers(
        harness.pool, tenant_id, user_id, ("2601.70001",), status="offered"
    )
    paper_id = paper_ids[0]
    abstract_en = "The original English abstract explains bounded verification for the prototype."
    abstract_id = "[id] Abstrak bahasa Indonesia menjelaskan verifikasi terbatas untuk prototipe."
    async with harness.pool.acquire() as conn:
        await conn.execute(
            """UPDATE papers SET abstract_en=$1, abstract_id=$2, translation_status='azure_translate'
               WHERE id=$3 AND tenant_id=$4 AND user_id=$5""",
            abstract_en,
            abstract_id,
            paper_id,
            tenant_id,
            user_id,
        )

    job = _build_job(tenant_id, user_id)
    repository = AsyncpgInactivityRepository(harness.pool)
    _, _, candidates, _, _ = await repository.load_context(job, _today())
    candidate = next(item for item in candidates if item.paper_id == paper_id)
    assert candidate.abstract_en == abstract_en
    assert candidate.abstract_en != abstract_id

    embedder = SelfHostedEnglishAbstractEmbedding()
    cache = AsyncpgEnglishEmbeddingCache(harness.pool, embedder)
    vector = await cache.vector_for(
        job=job,
        candidate=PersonalizationCandidate(
            candidate_id=str(candidate.paper_revision_id),
            abstract_en=candidate.abstract_en,
        ),
        embedding_model_version=embedder.version,
        expected_dimension=embedder.dimension,
    )
    assert vector is not None
    assert len(vector) == embedder.dimension

    english_hash = "sha256:" + sha256(abstract_en.encode("utf-8")).hexdigest()
    indonesian_hash = "sha256:" + sha256(abstract_id.encode("utf-8")).hexdigest()

    async with harness.pool.acquire() as conn:
        embedding = await conn.fetchrow(
            """SELECT paper_revision_id, source_hash, dimension FROM embeddings
               WHERE tenant_id=$1 AND user_id=$2 AND paper_revision_id=$3""",
            tenant_id,
            user_id,
            str(candidate.paper_revision_id),
        )
        await conn.execute(
            """INSERT INTO training_examples(
                   id, tenant_id, user_id, paper_revision_id, interest_score, label_source,
                   label_definition_version, abstract_text_hash, created_at, updated_at
               ) VALUES($1,$2,$3,$4,8,'manual','f134-t05',$5,now(),now())""",
            uuid4(),
            tenant_id,
            user_id,
            str(paper_id),
            indonesian_hash,
        )

    assert embedding is not None
    assert embedding["source_hash"] == english_hash
    assert embedding["source_hash"] != indonesian_hash
    assert int(embedding["dimension"]) == embedder.dimension

    training_repository = AsyncpgPersonalizationTrainingRepository(harness.pool)
    builder = PersonalizationDatasetBuilder(training_repository)
    with pytest.raises(InsufficientPersonalizationData) as excinfo:
        await builder.build(_build_job(tenant_id, user_id, "personalization_model_training"))
    # Baris dengan hash abstrak Indonesia tidak selaras dengan embedding lalu ditolak dataset.
    assert excinfo.value.reason == "no_usable_rows"
