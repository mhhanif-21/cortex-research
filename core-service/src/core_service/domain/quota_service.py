from abc import ABC, abstractmethod
from typing import Optional

class QuotaService(ABC):
    @abstractmethod
    def has_llm_quota(self, tenant_id: str) -> bool:
        """Check if the tenant has sufficient LLM quota."""
        pass

class MockQuotaService(QuotaService):
    def __init__(self, has_quota: bool = True):
        self._has_quota = has_quota

    def has_llm_quota(self, tenant_id: str) -> bool:
        return self._has_quota

    def set_quota(self, has_quota: bool):
        self._has_quota = has_quota

_quota_service = MockQuotaService()

def get_quota_service() -> QuotaService:
    return _quota_service

def set_quota_service(service: Optional[QuotaService]):
    global _quota_service
    _quota_service = service if service is not None else MockQuotaService()
