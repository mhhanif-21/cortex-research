"""Kontrak seed profil pemilik beserta kategori riset terurut."""

from __future__ import annotations

from typing import Literal

from pydantic import model_validator

from .base import ApiContractModel, CONTRACT_VERSION

OWNER_RESEARCH_GOAL = (
    "Memantau perkembangan AI untuk memperluas pengetahuan, menemukan ide baru, "
    "dan mengidentifikasi metode yang dapat diterapkan pada proyek."
)
OWNER_CATEGORY_NAMES = (
    "RAG",
    "Graph-RAG",
    "Machine Learning",
    "NLP",
    "Computer Vision",
    "Agentic AI",
    "Knowledge Graphs",
    "Explainable AI",
    "Federated Learning",
    "Transfer Learning",
    "Fine-tuning",
    "System Design",
    "AI Safety",
    "AI Evaluation",
)


class OwnerProfileSeedManifest(ApiContractModel):
    """Deklarasi seed pemilik yang immutable untuk bootstrap profil."""

    contract_version: Literal["core.v1"] = CONTRACT_VERSION
    research_goal: str = OWNER_RESEARCH_GOAL
    categories: tuple[str, ...] = OWNER_CATEGORY_NAMES
    active_topic_slots: tuple[int, ...] = tuple(range(1, 11))

    @model_validator(mode="after")
    def require_owner_seed_shape(self) -> "OwnerProfileSeedManifest":
        """Memvalidasi bentuk manifest seed sesuai nilai yang disetujui owner."""
        if self.research_goal != OWNER_RESEARCH_GOAL:
            raise ValueError("research_goal must match the owner-approved value")
        if self.categories != OWNER_CATEGORY_NAMES:
            raise ValueError("categories must match the ordered owner seed")
        if self.active_topic_slots != tuple(range(1, 11)):
            raise ValueError("only the first ten topic slots may be active")
        return self
