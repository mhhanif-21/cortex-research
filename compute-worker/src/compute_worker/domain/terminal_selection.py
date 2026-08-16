"""Typed state and command parsing for the S5A-T05 owner terminal loop.

The session keeps the selected paper tied to the active query and translation
batch. Network orchestration remains in the owner script so this module can be
tested without Arxiv or Azure access.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from typing import Literal

from compute_worker.domain.arxiv import RawCandidate, SearchOutput
from compute_worker.domain.arxiv_policy import ArxivSearchPlan
from compute_worker.domain.translation import TranslationBatchItem, TranslationBatchResult


CommandKind = Literal["select", "refresh", "change-category", "retranslate", "quit", "invalid"]


@dataclass(frozen=True)
class SelectionCommand:
    """One normalized owner command with no provider-facing raw input."""

    kind: CommandKind
    value: int | str | None = None
    reason: str | None = None


def parse_selection_command(raw: str, *, max_items: int = 10) -> SelectionCommand:
    """Parse one bounded terminal command.

    Numeric commands are one-based paper selections. ``change-category`` may
    optionally include a category key; the owner script prompts when omitted.
    Unknown or out-of-range input becomes ``invalid`` instead of raising.
    """

    normalized = raw.strip().lower()
    if normalized.isdecimal():
        selected = int(normalized)
        if 1 <= selected <= max_items:
            return SelectionCommand("select", selected)
        return SelectionCommand("invalid", reason=f"nomor paper harus antara 1 dan {max_items}")
    if normalized in {"refresh", "retranslate", "quit"}:
        return SelectionCommand(normalized)  # type: ignore[arg-type]
    if normalized == "change-category":
        return SelectionCommand("change-category")
    if normalized.startswith("change-category "):
        category = normalized.removeprefix("change-category ").strip()
        if category and " " not in category:
            return SelectionCommand("change-category", category)
    return SelectionCommand("invalid", reason="perintah valid: 1..10, refresh, change-category, retranslate, quit")


def _candidate_key(candidate: RawCandidate) -> tuple[str, str]:
    """Return the stable paper identity used for provenance checks."""

    return candidate.arxiv_id, candidate.revision


def _item_key(item: TranslationBatchItem) -> tuple[str, str]:
    """Return the stable translation identity used for provenance checks."""

    return item.arxiv_id, item.revision


def _candidate_source_hash(candidate: RawCandidate) -> str:
    """Recompute the canonical English source hash at the session boundary."""

    return sha256(candidate.abstract.encode("utf-8")).hexdigest()


@dataclass
class TerminalSelectionSession:
    """Mutable owner session whose active batch is replaced atomically."""

    plan: ArxivSearchPlan
    output: SearchOutput
    translation: TranslationBatchResult
    selected_index: int | None = None
    batch_number: int = 1

    def __post_init__(self) -> None:
        """Validate the initial retrieval/translation provenance boundary."""

        self._validate_batch(self.plan, self.output, self.translation)

    def select(self, one_based_index: int) -> TranslationBatchItem:
        """Select one active paper and return its translation item.

        Raises:
            ValueError: If the selection is outside the active batch.
        """

        if not 1 <= one_based_index <= len(self.translation.items):
            raise ValueError(f"selection must be between 1 and {len(self.translation.items)}")
        self.selected_index = one_based_index
        return self.translation.items[one_based_index - 1]

    def replace_batch(
        self,
        plan: ArxivSearchPlan,
        output: SearchOutput,
        translation: TranslationBatchResult,
    ) -> None:
        """Replace retrieval and translation together, clearing stale selection."""

        self._validate_batch(plan, output, translation)
        self.plan = plan
        self.output = output
        self.translation = translation
        self.selected_index = None
        self.batch_number += 1

    def replace_translation(self, translation: TranslationBatchResult) -> None:
        """Replace only translation when paper provenance remains unchanged."""

        if [_item_key(item) for item in translation.items] != [_item_key(item) for item in self.translation.items]:
            raise ValueError("translation batch provenance does not match the active papers")
        if [item.source_hash for item in translation.items] != [item.source_hash for item in self.translation.items]:
            raise ValueError("translation source_hash provenance does not match the active papers")
        self.translation = translation

    @staticmethod
    def _validate_batch(
        plan: ArxivSearchPlan,
        output: SearchOutput,
        translation: TranslationBatchResult,
    ) -> None:
        """Reject partial or mismatched batches before they reach the owner."""

        if len(output.candidates) != 10 or len(translation.items) != 10:
            raise ValueError("S5A-T05 requires exactly 10 papers in the active batch")
        if output.query_hash != plan.query_hash:
            raise ValueError("retrieval query_hash provenance does not match the active plan")
        if [_candidate_key(candidate) for candidate in output.candidates] != [_item_key(item) for item in translation.items]:
            raise ValueError("retrieval and translation provenance does not match")
        expected_hashes = [_candidate_source_hash(candidate) for candidate in output.candidates]
        if expected_hashes != [item.source_hash for item in translation.items]:
            raise ValueError("translation source_hash provenance does not match the English candidates")
