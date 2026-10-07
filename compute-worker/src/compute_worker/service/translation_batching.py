"""Pembagian batch translasi abstrak sesuai batas karakter dan jumlah item."""

from __future__ import annotations

from compute_worker.domain.translation import TranslationBatchItem
from compute_worker.integration.azure_translator_adapter import MAX_BATCH_ITEMS


def chunk_translation_items(
    items: list[TranslationBatchItem],
    *,
    max_characters: int,
    max_items: int = MAX_BATCH_ITEMS,
) -> list[list[TranslationBatchItem]]:
    """Bagi item berurutan menjadi batch yang mematuhi batas karakter dan jumlah."""

    if max_characters < 1 or max_items < 1:
        raise ValueError("translation chunk bounds must be positive")
    chunks: list[list[TranslationBatchItem]] = []
    current: list[TranslationBatchItem] = []
    current_characters = 0
    for item in items:
        item_characters = len(item.abstract_en)
        # Tutup batch saat penambahan item berikutnya melampaui batas karakter atau jumlah.
        if current and (current_characters + item_characters > max_characters or len(current) >= max_items):
            chunks.append(current)
            current = []
            current_characters = 0
        current.append(item)
        current_characters += item_characters
    if current:
        chunks.append(current)
    return chunks


__all__ = ["chunk_translation_items"]
