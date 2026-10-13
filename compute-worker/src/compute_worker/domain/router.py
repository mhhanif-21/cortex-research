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
    """
    Konteks eksekusi yang diteruskan ke setiap JobHandler saat job dieksekusi.

    Berisi informasi runtime yang tidak disimpan permanen di job_queue:
    - worker_id     : ID worker instance yang sedang menjalankan job ini.
    - correlation_id: UUID untuk tracing lintas service (SA-003, AID-002).
    - deadline      : Batas waktu absolut untuk attempt ini. Handler harus
                      berhenti dan menandai FAILED_RETRYABLE jika deadline terlampaui.

    Referensi: CLS-026 (class-diagram_worker-execution.md)
    """
    worker_id: str
    correlation_id: UUID
    deadline: datetime


class JobHandler(ABC):
    """Antarmuka penanganan satu job oleh worker."""
    @abstractmethod
    async def handle(self, job: Job, context: JobContext) -> JobOutcome | JobExecutionResult:
        """
        Proses job dan kembalikan outcome / execution result.

        Args:
            job    : Job entity dari job_queue (source of truth untuk lease/status).
            context: Konteks runtime eksekusi (worker_id, correlation_id, deadline).

        Returns:
            JobExecutionResult atau JobOutcome yang akan dipakai LeaseManager untuk update status job_queue.
        """

class JobRouter:
    """Router yang memetakan tipe job ke handler yang sesuai."""
    def __init__(self):
        self._handlers: Dict[str, JobHandler] = {}

    def register(self, job_type: str, handler: JobHandler):
        """Mendaftarkan handler untuk tipe job tertentu."""
        self._handlers[job_type] = handler

    async def route_and_handle(self, job: Job, context: JobContext) -> JobOutcome | JobExecutionResult:
        """
        Pilih handler berdasarkan job.type dan eksekusi dengan context.

        Args:
            job    : Job yang akan diproses.
            context: Konteks runtime (worker_id, correlation_id, deadline).

        Raises:
            ValueError: jika tidak ada handler terdaftar untuk job.type.
        """
        handler = self._handlers.get(job.type)
        if not handler:
            raise ValueError(f"Tidak ada handler untuk job type: {job.type!r}")
        return await handler.handle(job, context)
