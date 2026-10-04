import hashlib
from uuid import UUID
from typing import Optional
from compute_worker.domain.arxiv import RawCandidate
from compute_worker.domain.paper import Paper, PaperRepository

class PaperNormalizerService:
    def __init__(self, repository: PaperRepository):
        self.repository = repository

    def normalize(self, candidate: RawCandidate, tenant_id: UUID, user_id: UUID) -> Paper:
        """
        Normalizes a RawCandidate into a canonical Paper entity.
        Calculates SHA-256 abstract_hash and extracts source revision.
        """
        # Calculate SHA256 of the abstract text
        abstract_hash = hashlib.sha256(candidate.abstract.encode('utf-8')).hexdigest()
        
        # Determine source_revision (defaults to v1 if empty/missing)
        # Note: RawCandidate already has a revision field, but let's ensure it has a "v" prefix
        # or defaults properly if needed.
        revision = candidate.revision if candidate.revision else "v1"
        if not revision.startswith("v"):
            revision = f"v{revision}"
            
        return Paper(
            tenant_id=tenant_id,
            user_id=user_id,
            arxiv_id=candidate.arxiv_id,
            source_revision=revision,
            title=candidate.title,
            # For this simple normalization, we assume authors might be parsed or fetched later,
            # or just leave empty if not present in RawCandidate.
            authors=[], 
            abstract_en=candidate.abstract,
            published_at=candidate.published_at,
            abstract_hash=abstract_hash,
            status="discovered"
        )

    async def normalize_and_save(self, candidate: RawCandidate, tenant_id: UUID, user_id: UUID) -> Optional[Paper]:
        """
        Normalizes the candidate and attempts to save it.
        Returns the Paper if successfully saved, or None if it was a duplicate.
        """
        paper = self.normalize(candidate, tenant_id, user_id)
        saved = await self.repository.save_normalized_if_not_exists(paper)
        
        if saved:
            return paper
        return None
