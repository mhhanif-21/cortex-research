from typing import Optional
from datetime import datetime
from pydantic import BaseModel

class Category(BaseModel):
    id: str
    tenant_id: str
    user_id: str
    name: str
    description: str
    is_locked: bool = False
    archived_at: Optional[datetime] = None

    def lock(self):
        self.is_locked = True

    def unlock(self):
        self.is_locked = False

    def archive(self, timestamp: datetime):
        self.archived_at = timestamp

    def is_archived(self) -> bool:
        return self.archived_at is not None
