from abc import ABC, abstractmethod
from typing import Optional, List
from contracts.api.v1.sync import SyncBatch, SyncBatchResult, SyncResult

class SyncResolver(ABC):
    @abstractmethod
    def apply_batch(self, tenant_id: str, user_id: str, batch: SyncBatch) -> SyncBatchResult:
        pass

class MockSyncResolver(SyncResolver):
    def apply_batch(self, tenant_id: str, user_id: str, batch: SyncBatch) -> SyncBatchResult:
        results: List[SyncResult] = []
        for mut in batch.mutations:
            # Deterministic mock logic based on test strategy
            if mut.client_mutation_id == "00000000-0000-0000-0000-000000000000":
                results.append(SyncResult(client_mutation_id=mut.client_mutation_id, status="duplicate"))
            elif mut.base_version < 5 and mut.base_version > 0:
                results.append(SyncResult(
                    client_mutation_id=mut.client_mutation_id, 
                    status="conflict",
                    server_version=mut.base_version + 1,
                    conflict={"detail": "Server has newer version"}
                ))
            else:
                results.append(SyncResult(client_mutation_id=mut.client_mutation_id, status="applied", server_version=mut.base_version))
                
        return SyncBatchResult(results=results)

_sync_resolver = MockSyncResolver()

def get_sync_resolver() -> SyncResolver:
    return _sync_resolver

def set_sync_resolver(resolver: Optional[SyncResolver]):
    global _sync_resolver
    _sync_resolver = resolver if resolver is not None else MockSyncResolver()
