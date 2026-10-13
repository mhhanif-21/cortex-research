"""Skema kontrak mutasi dan hasil sinkronisasi batch klien."""

from typing import List, Literal, Optional, Dict, Any
from datetime import datetime
from pydantic import BaseModel, Field

class SyncMutation(BaseModel):
    """Satu mutasi sinkronisasi klien beserta versi dasarnya."""
    client_mutation_id: str
    resource_type: str
    resource_id: str
    operation: Literal["create", "update", "delete"]
    base_version: int = Field(..., ge=1)
    device_id: Optional[str] = None
    updated_at: Optional[datetime] = None
    payload: Optional[Dict[str, Any]] = None

class SyncBatch(BaseModel):
    """Kumpulan mutasi sinkronisasi yang dikirim klien."""
    mutations: List[SyncMutation] = Field(..., min_length=1, max_length=100)

class SyncResult(BaseModel):
    """Hasil penerapan satu mutasi sinkronisasi."""
    client_mutation_id: str
    status: Literal["applied", "duplicate", "conflict", "rejected"]
    server_version: Optional[int] = None
    conflict: Optional[Dict[str, Any]] = None

class SyncBatchResult(BaseModel):
    """Hasil pemrosesan sekumpulan mutasi sinkronisasi."""
    results: List[SyncResult]
