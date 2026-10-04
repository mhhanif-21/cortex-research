from typing import List
from pydantic import BaseModel, ConfigDict
from abc import ABC, abstractmethod

from compute_worker.domain.paper import Paper

class RankedCandidate(BaseModel):
    """
    Candidate paper that has been evaluated and ranked.
    """
    model_config = ConfigDict(frozen=True)
    
    paper: Paper
    score: float
    reason: str
    route: str

class RankedCandidateList(BaseModel):
    """
    Output payload of a ranking strategy.
    """
    model_config = ConfigDict(frozen=True)
    
    candidates: List[RankedCandidate]
    fallback_used: bool

class RankingInput(BaseModel):
    """
    Input provided to a ranking strategy.
    """
    model_config = ConfigDict(frozen=True)
    
    candidates: List[Paper]
    research_goals: str
    provider_enabled: bool = True
    excluded_arxiv_ids: List[str] = []

class RankingStrategy(ABC):
    """
    Port for ranking strategies.
    """
    
    @abstractmethod
    async def rank(self, input_data: RankingInput) -> RankedCandidateList:
        pass
