"""Konstanta, exception, dan protokol bersama untuk alur daily discovery."""

from __future__ import annotations

import json
from typing import Protocol, Sequence
from zoneinfo import ZoneInfo

from compute_worker.domain.arxiv_policy import ALLOWED_CATEGORIES
from compute_worker.domain.daily_discovery import DiscoveryCandidate
from compute_worker.domain.job import Job


JAKARTA = ZoneInfo("Asia/Jakarta")
MAX_FALLBACK_WINDOWS = 24
MAX_DAILY_OFFERS = 10
DISCOVERY_ROUTE_VERSION = "daily-discovery.v1"
DEFAULT_RESEARCH_GOAL = "Memantau perkembangan Artificial Intelligence, Machine Learning, dan implementasinya."

_CATEGORY_KEYS: dict[str, str] = {
    # Direct canonical keys
    **{k.casefold(): k for k in ALLOWED_CATEGORIES},
    # Human display names from canonical categories (e.g. "Natural Language Processing" -> "nlp")
    **{cat.owner_name.strip().casefold(): k for k, cat in ALLOWED_CATEGORIES.items()},
    # Subtopic aliases mapping to canonical arXiv categories
    "rag": "information-retrieval",
    "graph-rag": "information-retrieval",
    "agentic ai": "ai",
    "knowledge graphs": "ai",
    "explainable ai": "ai",
    "federated learning": "machine-learning",
    "transfer learning": "machine-learning",
    "fine-tuning": "machine-learning",
    "system design": "ai",
    "ai safety": "ai",
    "ai evaluation": "ai",
    "llm": "nlp",
    "large language models": "nlp",
}


def _parse_authors(raw: object) -> tuple[str, ...]:
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, (list, tuple)):
                raw = parsed
            else:
                return (raw.strip(),) if raw.strip() else ()
        except Exception:
            return (raw.strip(),) if raw.strip() else ()
    if isinstance(raw, (list, tuple)):
        items = [str(x).strip() for x in raw if str(x).strip()]
        if len(items) > 3 and items[0] == "[" and ('"' in items or "'" in items):
            try:
                parsed = json.loads("".join(items))
                if isinstance(parsed, (list, tuple)):
                    return tuple(str(x).strip() for x in parsed if str(x).strip())
            except Exception:
                pass
        return tuple(items)
    return ()


class DailyDiscoveryStateError(RuntimeError):
    """A durable discovery state is missing or belongs to another scope."""


class DailyRankingPort(Protocol):
    async def rank(
        self, *, job: Job, research_goal: str, candidates: Sequence[DiscoveryCandidate]
    ) -> tuple[str, ...]:
        """Return a complete stable ordering of canonical candidate IDs."""
