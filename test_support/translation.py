"""Adapter terjemahan rekaman untuk boundary eksternal suite worker."""

from compute_worker.domain.translation import TranslationBatchResult


class RecordingTranslator:
    """Mencatat batch terjemahan tanpa menggandakan algoritma handler produksi."""

    def __init__(self, *, max_characters: int, max_requests: int) -> None:
        """Menetapkan batas kuota dan daftar panggilan untuk satu skenario."""
        self.max_characters = max_characters
        self.max_requests = max_requests
        self.calls: list[list[str]] = []

    async def translate_batch(self, items):
        """Mengembalikan hasil boundary terjemahan bagi setiap item batch yang tercatat."""
        self.calls.append([item.arxiv_id for item in items])
        return TranslationBatchResult(
            items=[
                item.model_copy(update={
                    "abstract_id": f"Terjemahan {item.arxiv_id}",
                    "status": "azure_translate", "character_count": len(item.abstract_en),
                }) for item in items
            ],
            translator_version="test-v1", request_count=1, retry_count=0,
            total_character_count=sum(len(item.abstract_en) for item in items),
        )
