from typing import Optional, List, Literal
from pydantic import BaseModel
import uuid
from core_service.domain.paper import Paper, PaperStatus
from tests.support_arxiv_adapter import ArxivAdapter, ArxivParser
from core_service.domain.paper_repository import PaperRepository, get_paper_repo

class ManualInputResult(BaseModel):
    status: Literal["success", "redirect", "error"]
    paper: Optional[Paper] = None
    existing_paper_id: Optional[str] = None
    message: Optional[str] = None
    warnings: List[str] = []
    available_versions: List[int] = []

class ManualInputService:
    def __init__(self, repo: Optional[PaperRepository] = None, arxiv_adapter: Optional[ArxivAdapter] = None):
        if arxiv_adapter is None:
            raise ValueError("Arxiv adapter is required; no mock default is provided")
        self.repo = repo or get_paper_repo()
        self.arxiv_adapter = arxiv_adapter

    def process_input(self, tenant_id: str, user_id: str, input_str: str) -> ManualInputResult:
        arxiv_id = ArxivParser.parse(input_str)
        if not arxiv_id:
            return ManualInputResult(status="error", message="Invalid Arxiv ID or URL format")

        metadata = self.arxiv_adapter.fetch_metadata(arxiv_id)
        if not metadata:
            return ManualInputResult(status="error", message="Arxiv paper not found")

        # Check for existing report
        existing_paper = self.repo.get_paper_by_arxiv_id(tenant_id, metadata.arxiv_id)
        if existing_paper and existing_paper.status == PaperStatus.REPORT_READY:
            return ManualInputResult(status="redirect", existing_paper_id=existing_paper.id)

        warnings = []
        if metadata.is_withdrawn:
            warnings.append("Paper has been withdrawn by the authors.")

        # If unversioned requested but multiple versions exist
        available_versions = []
        if "v" not in arxiv_id and metadata.latest_version and metadata.latest_version > 1:
            warnings.append(f"A newer version (v{metadata.latest_version}) is selected automatically.")
            available_versions = list(range(1, metadata.latest_version + 1))

        if existing_paper:
            paper = existing_paper
            # Update metadata if needed
            paper.title = metadata.title
            paper.abstract_en = metadata.abstract_en
            paper.authors = metadata.authors
        else:
            paper = Paper(
                id=str(uuid.uuid4()),
                tenant_id=tenant_id,
                user_id=user_id,
                arxiv_id=metadata.arxiv_id,
                status=PaperStatus.PENDING_TRIAGE,
                version=1,
                title=metadata.title,
                abstract_en=metadata.abstract_en,
                authors=metadata.authors
            )

        self.repo.save(paper)
        
        return ManualInputResult(
            status="success",
            paper=paper,
            warnings=warnings,
            available_versions=available_versions
        )
