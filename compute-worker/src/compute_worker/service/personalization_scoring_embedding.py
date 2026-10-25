"""Embedding token-hash lokal dan cache PostgreSQL untuk personalization scoring."""

from __future__ import annotations

from hashlib import sha256
import math
import re
from typing import Any
from uuid import uuid4

from compute_worker.domain.job import Job
from compute_worker.service.personalization_scoring_types import (
    SELF_HOSTED_EMBEDDING_DIMENSION,
    SELF_HOSTED_EMBEDDING_MODEL_VERSION,
    PersonalizationCandidate,
    PersonalizationScoringError,
)
from compute_worker.service.personalization_scoring_utils import (
    _parse_vector,
    _vector_literal,
)


_TOKEN_PATTERN = re.compile(r"[a-z0-9]+")


class SelfHostedEnglishAbstractEmbedding:
    """A versioned local token-hash embedding with no network or provider call."""

    version = SELF_HOSTED_EMBEDDING_MODEL_VERSION
    dimension = SELF_HOSTED_EMBEDDING_DIMENSION

    def embed(self, abstract_en: str) -> tuple[float, ...]:
        """Menghasilkan vektor embedding dari abstrak berbahasa Inggris."""
        tokens = _TOKEN_PATTERN.findall(abstract_en.casefold())
        if not tokens:
            raise PersonalizationScoringError("original English abstract has no usable tokens")
        values = [0.0] * self.dimension
        grams = tokens + [f"{left}_{right}" for left, right in zip(tokens, tokens[1:])]
        for gram in grams:
            digest = sha256(f"{self.version}\x00{gram}".encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % self.dimension
            values[index] += 1.0 if digest[4] & 1 else -1.0
        norm = math.sqrt(sum(value * value for value in values))
        if not math.isfinite(norm) or norm == 0.0:
            raise PersonalizationScoringError("original English abstract produced no embedding")
        return tuple(value / norm for value in values)


class AsyncpgEnglishEmbeddingCache:
    """PostgreSQL cache that recomputes only after original text or model version changes."""

    def __init__(self, pool: Any, embedder: SelfHostedEnglishAbstractEmbedding) -> None:
        """Mengikat pool, embedder untuk operasi AsyncpgEnglishEmbeddingCache."""
        self._pool = pool
        self._embedder = embedder

    async def vector_for(
        self,
        *,
        job: Job,
        candidate: PersonalizationCandidate,
        embedding_model_version: str,
        expected_dimension: int,
    ) -> tuple[float, ...] | None:
        """Mengambil atau menghitung vektor embedding untuk kandidat tertentu."""
        if (
            embedding_model_version != self._embedder.version
            or expected_dimension != self._embedder.dimension
        ):
            return None
        source_hash = "sha256:" + sha256(candidate.abstract_en.encode("utf-8")).hexdigest()
        cached = await self._pool.fetchval(
            """
            SELECT vector::text FROM embeddings
            WHERE tenant_id=$1 AND user_id=$2 AND paper_revision_id=$3
              AND embedding_model_version=$4 AND source_hash=$5 AND dimension=$6
            """,
            job.tenant_id,
            job.user_id,
            candidate.candidate_id,
            embedding_model_version,
            source_hash,
            expected_dimension,
        )
        if cached is not None:
            return _parse_vector(cached, expected_dimension)

        vector = self._embedder.embed(candidate.abstract_en)
        row = await self._pool.fetchrow(
            """
            INSERT INTO embeddings(
                id,tenant_id,user_id,paper_revision_id,embedding_model_version,dimension,vector,source_hash
            ) VALUES($1,$2,$3,$4,$5,$6,$7::vector,$8)
            ON CONFLICT (user_id,paper_revision_id,embedding_model_version) DO UPDATE
              SET dimension=EXCLUDED.dimension,vector=EXCLUDED.vector,source_hash=EXCLUDED.source_hash,
                  updated_at=now(),version=embeddings.version+1
              WHERE embeddings.tenant_id=$2
            RETURNING vector::text
            """,
            uuid4(),
            job.tenant_id,
            job.user_id,
            candidate.candidate_id,
            embedding_model_version,
            expected_dimension,
            _vector_literal(vector),
            source_hash,
        )
        if row is None:
            return None
        return _parse_vector(row["vector"], expected_dimension)
