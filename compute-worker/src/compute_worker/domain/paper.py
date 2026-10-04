from datetime import datetime
from typing import List, Optional
from uuid import UUID, uuid4
from pydantic import BaseModel, Field, ConfigDict
from abc import ABC, abstractmethod

class Paper(BaseModel):
    """
    Normalized Paper entity representing the core domain shape in BDATA-001.
    """
    model_config = ConfigDict(frozen=True)
    
    id: UUID = Field(default_factory=uuid4)
    tenant_id: UUID
    user_id: UUID
    arxiv_id: str
    source_revision: str
    title: str
    authors: List[str]
    abstract_en: str
    abstract_id: Optional[str] = None
    translation_status: str = "pending"
    published_at: datetime
    status: str = ("discovered"
                   ""
                   "")  # enum paper_status: discovered, offered, pending_triage...
    abstract_hash: str

    @property
    def canonical_identity(self) -> str:
        """Returns the canonical identity string as defined in AID-008."""
        return f"arxiv:{self.arxiv_id}{self.source_revision}"

class PaperRepository(ABC):
    """
    Repository port for Paper persistence and deduplication check.
    """
    
    @abstractmethod
    async def save_normalized_if_not_exists(self, paper: Paper) -> bool:
        """
        Attempts to save the normalized paper. 
        Returns True if saved successfully.
        Returns False if a duplicate (tenant_id, arxiv_id, source_revision) already exists.
        """
        pass
