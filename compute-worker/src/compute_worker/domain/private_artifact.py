"""Private immutable artifact storage boundary.

The domain exposes opaque references and integrity metadata only. Concrete
storage adapters own the bytes, permissions, and persistence details.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime


class PrivateArtifactError(Exception):
    """Base error for private artifact validation or persistence failures."""


@dataclass(frozen=True)
class PrivateArtifactRecord:
    """Opaque private reference plus integrity metadata for one immutable object."""

    ref: str
    content_hash: str
    content_length: int
    content_type: str
    created_at: datetime


class PrivateArtifactStore(ABC):
    """Port for private, immutable, content-addressed artifact persistence."""

    @abstractmethod
    def put_immutable(
        self,
        *,
        key: str,
        payload: bytes,
        content_type: str,
        metadata: dict[str, str],
    ) -> PrivateArtifactRecord:
        """Persist bytes atomically and return an opaque private URI."""

    @abstractmethod
    def read(self, ref: str) -> bytes:
        """Read an object by opaque private URI for downstream worker nodes."""
