from typing import List, Literal, Optional, Dict, Any
from datetime import datetime
from pydantic import BaseModel, Field

class SyncMutation(BaseModel):
    client_mutation_id: str
    resource_type: str
    resource_id: str
    operation: Literal["create", "update", "delete"]
    base_version: int = Field(..., ge=1)
    device_id: Optional[str] = None
    updated_at: Optional[datetime] = None
    payload: Optional[Dict[str, Any]] = None

class SyncBatch(BaseModel):
    mutations: List[SyncMutation] = Field(..., min_length=1, max_length=100)

class SyncResult(BaseModel):
    client_mutation_id: str
    status: Literal["applied", "duplicate", "conflict", "rejected"]
    server_version: Optional[int] = None
    conflict: Optional[Dict[str, Any]] = None

class SyncBatchResult(BaseModel):
    results: List[SyncResult]
