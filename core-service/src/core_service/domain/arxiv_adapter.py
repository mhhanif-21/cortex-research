import re
from typing import Optional, List
from pydantic import BaseModel
from abc import ABC, abstractmethod

class ArxivMetadata(BaseModel):
    arxiv_id: str
    version: int
    title: str
    abstract_en: str
    authors: List[str]
    is_withdrawn: bool = False
    latest_version: Optional[int] = None
    published_at: str

class ArxivParser:
    @staticmethod
    def parse(input_str: str) -> Optional[str]:
        # Examples: "2401.12345", "2401.12345v2", "https://arxiv.org/abs/2401.12345"
        match = re.search(r'(\d{4}\.\d{4,5}(?:v\d+)?)', input_str)
        if match:
            return match.group(1)
        return None

class ArxivAdapter(ABC):
    @abstractmethod
    def fetch_metadata(self, arxiv_id: str) -> Optional[ArxivMetadata]:
        pass

class MockArxivAdapter(ArxivAdapter):
    def fetch_metadata(self, arxiv_id: str) -> Optional[ArxivMetadata]:
        # Handle invalid ids
        if arxiv_id == "0000.00000":
            return None
            
        base_id = arxiv_id
        version = 1
        
        # Check if version is specified
        v_match = re.search(r'(.*)v(\d+)$', arxiv_id)
        if v_match:
            base_id = v_match.group(1)
            version = int(v_match.group(2))
        else:
            # If unversioned, mock behavior is to assume v2 is the latest for specific test IDs
            if arxiv_id == "2401.12345":
                version = 2
                arxiv_id = f"{arxiv_id}v2"

        is_withdrawn = (base_id == "9999.99999")
        
        return ArxivMetadata(
            arxiv_id=arxiv_id,
            version=version,
            title="Mock Paper Title",
            abstract_en="Mock abstract content",
            authors=["John Doe"],
            is_withdrawn=is_withdrawn,
            latest_version=2 if base_id == "2401.12345" else version,
            published_at="2024-01-01T00:00:00Z"
        )
