from abc import ABC, abstractmethod
from typing import Dict, Type
import logging
from .job import Job, JobOutcome

logger = logging.getLogger(__name__)

class JobHandler(ABC):
    @abstractmethod
    async def handle(self, job: Job) -> JobOutcome:
        """Process the job and return the outcome."""
        pass

class JobRouter:
    def __init__(self):
        self._handlers: Dict[str, JobHandler] = {}

    def register(self, job_type: str, handler: JobHandler):
        self._handlers[job_type] = handler

    async def route_and_handle(self, job: Job) -> JobOutcome:
        handler = self._handlers.get(job.type)
        if not handler:
            raise ValueError(f"No handler registered for job type: {job.type}")
        
        return await handler.handle(job)
