"""Router dispatch tipe pekerjaan ke handler terdaftar."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Dict
from uuid import UUID
import logging
from .job import Job, JobOutcome, JobExecutionResult

logger = logging.getLogger(__name__)

@dataclass(frozen=True)
class JobContext:
    """Konteks eksekusi yang diteruskan ke setiap JobHandler saat job dieksekusi."""
    worker_id: str
    correlation_id: UUID
    deadline: datetime


class JobHandler(ABC):
    """Antarmuka penanganan satu job oleh worker."""
    @abstractmethod
    async def handle(self, job: Job, context: JobContext) -> JobOutcome | JobExecutionResult:
        """Proses job dan kembalikan outcome / execution result."""

class JobRouter:
    """Router yang memetakan tipe job ke handler yang sesuai."""
    def __init__(self):
        """Menginisialisasi koleksi dan state internal JobRouter untuk satu instance."""
        self._handlers: Dict[str, JobHandler] = {}

    def register(self, job_type: str, handler: JobHandler):
        """Mendaftarkan handler untuk tipe job tertentu."""
        self._handlers[job_type] = handler

    async def route_and_handle(self, job: Job, context: JobContext) -> JobOutcome | JobExecutionResult:
        """Pilih handler berdasarkan job.type dan eksekusi dengan context."""
        handler = self._handlers.get(job.type)
        if not handler:
            raise ValueError(f"Tidak ada handler untuk job type: {job.type!r}")
        return await handler.handle(job, context)
