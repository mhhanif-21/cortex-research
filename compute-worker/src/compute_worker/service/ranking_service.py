from typing import List
from compute_worker.domain.paper import Paper
from compute_worker.domain.ranking import RankingInput, RankedCandidateList, RankedCandidate, RankingStrategy

class MockLlmRankingStrategy(RankingStrategy):
    """
    Mock ranking strategy that mimics LLM evaluation deterministically.
    """
    
    def _deterministic_score(self, paper: Paper) -> float:
        """
        Calculates a deterministic mock score based on abstract length 
        to simulate model evaluation without stochasticity.
        Ensures it only uses abstract_en (English).
        """
        return float(len(paper.abstract_en) % 100)

    def _tie_break_sort(self, rc: RankedCandidate):
        """
        Sort key tuple representing the tie-break policy defined in AID-017:
        1. higher valid model/LLM relevance score (negative for descending sort)
        2. candidate source/search rank (we'll proxy this as 0 for mock since we lack raw rank in Paper entity)
        3. newer Arxiv published_at (descending)
        4. canonical candidate_id ascending (stable tie-break)
        """
        return (
            -rc.score, 
            0, # Placeholder for search rank
            -rc.paper.published_at.timestamp(), 
            rc.paper.canonical_identity
        )

    async def rank(self, input_data: RankingInput) -> RankedCandidateList:
        """
        Executes the mock ranking pipeline including exclusion, fallback, scoring, and tie-break.
        """
        
        # 1. Scope/exclusion filter
        eligible_candidates = [
            p for p in input_data.candidates 
            if p.canonical_identity not in input_data.excluded_arxiv_ids
        ]

        # 2. Provider fallback check
        if not input_data.provider_enabled:
            # Fallback path: return empty success or a rule-based safe default.
            # We return empty for the fallback mimicking "no candidates passed fallback triage".
            return RankedCandidateList(candidates=[], fallback_used=True)

        # 3. Score eligible candidates
        ranked_items = []
        for paper in eligible_candidates:
            score = self._deterministic_score(paper)
            rc = RankedCandidate(
                paper=paper,
                score=score,
                reason="Mock evaluated on english abstract length.",
                route="mock_llm"
            )
            ranked_items.append(rc)

        # 4. Tie-break sort
        ranked_items.sort(key=self._tie_break_sort)

        return RankedCandidateList(
            candidates=ranked_items,
            fallback_used=False
        )
