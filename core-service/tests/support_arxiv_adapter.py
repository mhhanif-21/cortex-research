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
