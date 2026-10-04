import pytest
from datetime import datetime, timezone
from uuid import uuid4

from compute_worker.domain.paper import Paper
from compute_worker.domain.ranking import RankingInput
from compute_worker.service.ranking_service import MockLlmRankingStrategy

@pytest.fixture
def strategy():
    return MockLlmRankingStrategy()

@pytest.fixture
def base_paper():
    def _create(arxiv_id="1234.5678", source_revision="v1", abstract_en="Test", pub_year=2024, pub_month=1):
        return Paper(
            tenant_id=uuid4(),
            user_id=uuid4(),
            arxiv_id=arxiv_id,
            source_revision=source_revision,
            title="A Sample Title",
            authors=["Alice"],
            abstract_en=abstract_en,
            published_at=datetime(pub_year, pub_month, 1, tzinfo=timezone.utc),
            abstract_hash="hash"
        )
    return _create

@pytest.mark.asyncio
async def test_ranking_uses_english_abstract(strategy, base_paper):
    """TC-001: ranking uses English abstract"""
    # Create paper with translation_status="pending", showing it doesn't need translation.
    p = base_paper(abstract_en="English Text")
    
    input_data = RankingInput(
        candidates=[p],
        research_goals="find interesting AI stuff",
        provider_enabled=True
    )
    
    res = await strategy.rank(input_data)
    
    assert not res.fallback_used
    assert len(res.candidates) == 1
    assert res.candidates[0].paper.canonical_identity == p.canonical_identity
    # Verify score uses length of 'English Text'
    assert res.candidates[0].score == float(len("English Text") % 100)

@pytest.mark.asyncio
async def test_tie_break_stable(strategy, base_paper):
    """TC-002: tie-break stable (score -> date -> ID)"""
    # Create papers with exact same length of abstract_en to force tie on score.
    p1 = base_paper(arxiv_id="1111", abstract_en="Same", pub_month=1) # Older
    p2 = base_paper(arxiv_id="2222", abstract_en="Same", pub_month=2) # Newer
    p3 = base_paper(arxiv_id="3333", abstract_en="Same", pub_month=2) # Tie date, higher ID
    p4 = base_paper(arxiv_id="4444", abstract_en="DiffLength", pub_month=1) # Diff score
    
    input_data = RankingInput(
        candidates=[p1, p2, p3, p4],
        research_goals="Goals",
    )
    
    res = await strategy.rank(input_data)
    
    c = res.candidates
    assert len(c) == 4
    
    # "DiffLength" has len 10, "Same" has len 4. 
    # Sorting is descending score. So "DiffLength" (10) wins.
    assert c[0].paper.arxiv_id == "4444"
    
    # The tied ones are p1, p2, p3 (score 4)
    # Date tiebreak descending: p2 and p3 (month 2) beat p1 (month 1).
    # ID tiebreak ascending: "2222" beats "3333".
    assert c[1].paper.arxiv_id == "2222"
    assert c[2].paper.arxiv_id == "3333"
    assert c[3].paper.arxiv_id == "1111"

@pytest.mark.asyncio
async def test_provider_disabled_fallback(strategy, base_paper):
    """TC-003: provider disabled fallback"""
    p = base_paper()
    input_data = RankingInput(
        candidates=[p],
        research_goals="Goals",
        provider_enabled=False  # Kill switch triggered
    )
    
    res = await strategy.rank(input_data)
    
    assert res.fallback_used is True
    assert len(res.candidates) == 0

@pytest.mark.asyncio
async def test_excluded_candidate_skipped(strategy, base_paper):
    """TC-004: excluded candidate skipped without requery"""
    p1 = base_paper(arxiv_id="1111")
    p2 = base_paper(arxiv_id="2222")
    
    input_data = RankingInput(
        candidates=[p1, p2],
        research_goals="Goals",
        excluded_arxiv_ids=[p1.canonical_identity]
    )
    
    res = await strategy.rank(input_data)
    
    assert not res.fallback_used
    assert len(res.candidates) == 1
    assert res.candidates[0].paper.canonical_identity == p2.canonical_identity
