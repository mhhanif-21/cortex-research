"""Production daily-fetch and ranking orchestration backed only by PostgreSQL.

Modul ini berfungsi sebagai fasad publik yang menyatukan kembali seluruh simbol
agar seluruh importer lama tetap bekerja tanpa perubahan.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Protocol, Sequence
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from compute_worker.domain.arxiv import ArxivPort, RawCandidate
from compute_worker.domain.arxiv_policy import ALLOWED_CATEGORIES, build_search_plan, execute_search
from compute_worker.domain.daily_discovery import (
    DailyDiscoveryResult,
    DiscoveryCandidate,
    DiscoveryTopicSlot,
)
from compute_worker.domain.job import Job
from compute_worker.service.daily_discovery_common import (
    DEFAULT_RESEARCH_GOAL,
    DISCOVERY_ROUTE_VERSION,
    JAKARTA,
    MAX_DAILY_OFFERS,
    MAX_FALLBACK_WINDOWS,
    DailyDiscoveryStateError,
    DailyRankingPort,
    _CATEGORY_KEYS,
    _parse_authors,
)
from compute_worker.service.daily_discovery_repository import AsyncpgDailyDiscoveryRepository
from compute_worker.service.daily_discovery_service import DailyDiscoveryService


__all__ = [
    "AsyncpgDailyDiscoveryRepository", "DailyDiscoveryService", "DailyDiscoveryStateError",
    "DailyRankingPort", "DISCOVERY_ROUTE_VERSION", "MAX_FALLBACK_WINDOWS",
]
