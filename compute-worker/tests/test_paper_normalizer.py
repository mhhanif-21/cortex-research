import pytest
import hashlib
from uuid import uuid4
from datetime import datetime, timezone

from compute_worker.domain.arxiv import RawCandidate
from compute_worker.domain.paper import Paper, PaperRepository
from compute_worker.service.paper_normalizer import PaperNormalizerService

class FakePaperRepository(PaperRepository):
    def __init__(self):
        self._store = {}

    async def save_normalized_if_not_exists(self, paper: Paper) -> bool:
        key = (paper.tenant_id, paper.arxiv_id, paper.source_revision)
        if key in self._store:
            return False
        self._store[key] = paper
        return True

@pytest.fixture
def repo():
    return FakePaperRepository()

@pytest.fixture
def service(repo):
    return PaperNormalizerService(repository=repo)

@pytest.fixture
def sample_candidate():
    return RawCandidate(
        arxiv_id="2401.12345",
        revision="v1",
        title="Sample Paper",
        abstract="This is the English abstract.",
        published_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
        source_url="https://arxiv.org/abs/2401.12345v1",
        search_rank=1
    )

@pytest.mark.asyncio
async def test_normal_arxiv_candidate_normalized(service, sample_candidate):
    """TC-001: normal Arxiv candidate normalized"""
    tenant_id = uuid4()
    user_id = uuid4()
    
    paper = service.normalize(sample_candidate, tenant_id, user_id)
    
    # Assert fields are mapped
    assert paper.tenant_id == tenant_id
    assert paper.user_id == user_id
    assert paper.arxiv_id == "2401.12345"
    assert paper.source_revision == "v1"
    assert paper.title == "Sample Paper"
    
    # Assert identity is canonical
    assert paper.canonical_identity == "arxiv:2401.12345v1"
    
    # Assert abstract hash
    expected_hash = hashlib.sha256(b"This is the English abstract.").hexdigest()
    assert paper.abstract_hash == expected_hash

@pytest.mark.asyncio
async def test_duplicate_same_revision_reused_rejected(service, sample_candidate):
    """TC-002: duplicate same revision reused/rejected"""
    tenant_id = uuid4()
    user_id = uuid4()
    
    # First save should succeed
    p1 = await service.normalize_and_save(sample_candidate, tenant_id, user_id)
    assert p1 is not None
    
    # Second save with exact same identity should be rejected
    p2 = await service.normalize_and_save(sample_candidate, tenant_id, user_id)
    assert p2 is None

@pytest.mark.asyncio
async def test_new_revision_distinct(service, sample_candidate):
    """TC-003: new revision distinct"""
    tenant_id = uuid4()
    user_id = uuid4()
    
    # Save v1
    p1 = await service.normalize_and_save(sample_candidate, tenant_id, user_id)
    assert p1 is not None
    
    # Mutate to v2
    v2_candidate = RawCandidate(
        arxiv_id=sample_candidate.arxiv_id,
        revision="v2",
        title=sample_candidate.title,
        abstract="Updated abstract",
        published_at=sample_candidate.published_at,
        source_url="https://arxiv.org/abs/2401.12345v2",
        search_rank=1
    )
    
    # Save v2
    p2 = await service.normalize_and_save(v2_candidate, tenant_id, user_id)
    assert p2 is not None
    assert p2.source_revision == "v2"
    assert p2.canonical_identity == "arxiv:2401.12345v2"
    assert p2.abstract_hash != p1.abstract_hash

@pytest.mark.asyncio
async def test_english_abstract_retained(service, sample_candidate):
    """TC-004: English abstract retained as canonical"""
    tenant_id = uuid4()
    user_id = uuid4()
    
    paper = service.normalize(sample_candidate, tenant_id, user_id)
    
    # abstract_en must match raw abstract directly.
    # translation_status is pending by default.
    assert paper.abstract_en == "This is the English abstract."
    assert paper.translation_status == "pending"
