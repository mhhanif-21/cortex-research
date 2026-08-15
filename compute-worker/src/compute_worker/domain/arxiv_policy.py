"""Deterministic Arxiv category and query policy for S5A-T02.

This module prepares and validates the owner-facing search boundary before an
Arxiv adapter is called. It does not perform network I/O, rank papers, or
fabricate candidates. The policy is versioned so the exact query semantics can
be audited and reproduced by later terminal E2E tasks.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import re
from typing import Iterable, Literal, Mapping

from pydantic import BaseModel, ConfigDict

from compute_worker.domain.arxiv import ArxivPort, SearchInput, SearchOutput


POLICY_VERSION = "s5a-t02-v1"
DEFAULT_LIMIT = 10
MAX_LIMIT = 10
DATE_WINDOW = timedelta(hours=24)
MAX_DATE_WINDOW = timedelta(days=31)
KeywordVariant = Literal["broad", "narrow"]


class ArxivPolicyError(ValueError):
    """Base class for owner-input policy failures."""


class InvalidCategoryError(ArxivPolicyError):
    """Raised when the owner selects a category outside the allowlist."""


class InvalidLimitError(ArxivPolicyError):
    """Raised when the requested result count exceeds the approved bound."""


class UnsupportedQueryError(ArxivPolicyError):
    """Raised when keywords contain unsupported/raw Arxiv query syntax."""


class InvalidSearchPlanError(ArxivPolicyError):
    """Raised when a public plan does not match the canonical policy."""


class CategoryDefinition(BaseModel):
    """Stable mapping from an owner key to one canonical Arxiv category."""

    model_config = ConfigDict(frozen=True)

    key: str
    owner_name: str
    arxiv_category: str


# Owner-facing keys remain stable even if the terminal label is translated.
# The values are canonical Arxiv categories, not arbitrary provider input.
ALLOWED_CATEGORIES: Mapping[str, CategoryDefinition] = {
    "ai": CategoryDefinition(key="ai", owner_name="Artificial Intelligence", arxiv_category="cs.AI"),
    "machine-learning": CategoryDefinition(
        key="machine-learning", owner_name="Machine Learning", arxiv_category="cs.LG"
    ),
    "nlp": CategoryDefinition(key="nlp", owner_name="Natural Language Processing", arxiv_category="cs.CL"),
    "computer-vision": CategoryDefinition(
        key="computer-vision", owner_name="Computer Vision", arxiv_category="cs.CV"
    ),
    "information-retrieval": CategoryDefinition(
        key="information-retrieval", owner_name="Information Retrieval", arxiv_category="cs.IR"
    ),
    "statistical-ml": CategoryDefinition(
        key="statistical-ml", owner_name="Statistical Machine Learning", arxiv_category="stat.ML"
    ),
}


class ArxivSearchPlan(BaseModel):
    """Immutable, displayable search plan produced before provider access.

    The plan carries the canonical query, date window, sort, limit, and hash.
    Its ``to_search_input`` method is the only conversion needed by an Arxiv
    adapter after the execution boundary revalidates the plan.
    """

    model_config = ConfigDict(frozen=True)

    policy_version: str
    category_key: str
    category_name: str
    arxiv_category: str
    keyword_variant: KeywordVariant
    keywords: tuple[str, ...]
    page: int
    limit: int
    date_from: datetime
    date_to: datetime
    sort_by: Literal["submittedDate"]
    sort_order: Literal["ascending", "descending"]
    query: str
    query_hash: str

    def to_search_input(self) -> SearchInput:
        """Return the validated DTO accepted by ``ArxivPort``."""

        return SearchInput(
            keyword_variant=self.keyword_variant,
            keywords=list(self.keywords),
            page=self.page,
            limit=self.limit,
            query_hash=self.query_hash,
            query=self.query,
            category_key=self.category_key,
            arxiv_category=self.arxiv_category,
            date_from=self.date_from,
            date_to=self.date_to,
            sort_by=self.sort_by,
            sort_order=self.sort_order,
        )

    def owner_summary(self) -> str:
        """Render the exact non-secret policy owner sees before retrieval."""

        return (
            f"policy={self.policy_version} category={self.category_key} "
            f"category_name={self.category_name} "
            f"arxiv_category={self.arxiv_category} variant={self.keyword_variant} "
            f"date_from={self.date_from.isoformat()} date_to={self.date_to.isoformat()} "
            f"sort={self.sort_by}:{self.sort_order} limit={self.limit} "
            f"query={self.query} query_hash={self.query_hash}"
        )


def _normalize_keywords(keywords: Iterable[str]) -> tuple[str, ...]:
    """Normalize plain keyword phrases and reject raw provider syntax."""

    normalized: list[str] = []
    forbidden = set("&|!()[]{}:\"\r\n")
    for raw_keyword in keywords:
        if not isinstance(raw_keyword, str):
            raise UnsupportedQueryError("keywords must contain strings")
        keyword = " ".join(raw_keyword.split())
        if not keyword:
            raise UnsupportedQueryError("keywords must not be empty")
        if any(character in forbidden for character in keyword):
            raise UnsupportedQueryError("raw Arxiv query syntax is not supported")
        if re.search(r"\b(?:and|or|not)\b", keyword, flags=re.IGNORECASE):
            raise UnsupportedQueryError("boolean query operators are not supported")
        if keyword.casefold() not in {item.casefold() for item in normalized}:
            normalized.append(keyword)

    if not normalized:
        raise UnsupportedQueryError("at least one keyword is required")
    return tuple(normalized)


def _normalize_now(now: datetime | None) -> datetime:
    """Normalize an injected clock value to an aware UTC timestamp."""

    value = now or datetime.now(timezone.utc)
    if value.tzinfo is None:
        raise UnsupportedQueryError("now must include a timezone")
    return value.astimezone(timezone.utc).replace(second=0, microsecond=0)


def build_search_plan(
    *,
    category_key: str,
    keyword_variant: str,
    keywords: Iterable[str],
    page: int = 1,
    limit: int = DEFAULT_LIMIT,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    now: datetime | None = None,
) -> ArxivSearchPlan:
    """Build a deterministic policy plan without contacting Arxiv.

    Args:
        category_key: One of the owner-facing keys in ``ALLOWED_CATEGORIES``.
        keyword_variant: Existing contract variant, ``broad`` or ``narrow``.
        keywords: Plain keyword phrases; provider query operators are rejected.
        page: One-based provider page number.
        limit: Requested result count, bounded to at most ten.
        date_from: Optional aware UTC window start; defaults to 24 hours before ``date_to``.
        date_to: Optional aware UTC window end; defaults to the injected/current UTC time.
        now: Optional aware clock value for deterministic tests.

    Returns:
        An immutable ``ArxivSearchPlan`` containing the exact query and hash.

    Raises:
        ArxivPolicyError: If any owner input violates the policy boundary.
    """

    category = ALLOWED_CATEGORIES.get(category_key)
    if category is None:
        allowed = ", ".join(ALLOWED_CATEGORIES)
        raise InvalidCategoryError(f"unsupported category; allowed={allowed}")
    if keyword_variant not in {"broad", "narrow"}:
        raise UnsupportedQueryError("keyword_variant must be broad or narrow")
    if isinstance(page, bool) or not isinstance(page, int) or page < 1:
        raise UnsupportedQueryError("page must be a positive integer")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_LIMIT:
        raise InvalidLimitError(f"limit must be between 1 and {MAX_LIMIT}")

    normalized_keywords = _normalize_keywords(keywords)
    if (date_from is None) != (date_to is None):
        raise UnsupportedQueryError("date_from and date_to must be provided together")
    if date_from is None and date_to is None:
        normalized_date_to = _normalize_now(now)
        normalized_date_from = normalized_date_to - DATE_WINDOW
    else:
        normalized_date_from = _normalize_now(date_from)
        normalized_date_to = _normalize_now(date_to)
        if normalized_date_to <= normalized_date_from:
            raise UnsupportedQueryError("date window must have a positive duration")
        if normalized_date_to - normalized_date_from > MAX_DATE_WINDOW:
            raise UnsupportedQueryError("date window exceeds the 31-day policy bound")
    date_range = f"[{normalized_date_from:%Y%m%d%H%M} TO {normalized_date_to:%Y%m%d%H%M}]"
    keyword_query = " OR ".join(f'all:"{keyword}"' for keyword in normalized_keywords)
    query = f"cat:{category.arxiv_category} AND submittedDate:{date_range} AND ({keyword_query})"
    query_hash = sha256(query.encode("utf-8")).hexdigest()

    return ArxivSearchPlan(
        policy_version=POLICY_VERSION,
        category_key=category.key,
        category_name=category.owner_name,
        arxiv_category=category.arxiv_category,
        keyword_variant=keyword_variant,
        keywords=normalized_keywords,
        page=page,
        limit=limit,
        date_from=normalized_date_from,
        date_to=normalized_date_to,
        sort_by="submittedDate",
        sort_order="descending",
        query=query,
        query_hash=query_hash,
    )


async def execute_search(adapter: ArxivPort, plan: ArxivSearchPlan) -> SearchOutput:
    """Revalidate and execute a plan through the provider port.

    ``ArxivSearchPlan`` is a public Pydantic model and can be constructed
    directly by internal callers. Rebuilding the canonical plan from its
    semantic inputs and comparing every field closes that bypass: an invalid
    or tampered plan raises before the adapter is called.

    Raises:
        InvalidSearchPlanError: If the plan is not canonical for this policy.
    """

    if not isinstance(plan, ArxivSearchPlan):
        raise InvalidSearchPlanError("search plan must be an ArxivSearchPlan")

    try:
        canonical_plan = build_search_plan(
            category_key=plan.category_key,
            keyword_variant=plan.keyword_variant,
            keywords=plan.keywords,
            page=plan.page,
            limit=plan.limit,
            date_from=plan.date_from,
            date_to=plan.date_to,
        )
    except ArxivPolicyError as exc:
        raise InvalidSearchPlanError(f"search plan failed policy validation: {exc}") from exc

    if plan != canonical_plan:
        raise InvalidSearchPlanError("search plan does not match the canonical policy")

    return await adapter.search_arxiv(plan.to_search_input())
