"""Regresi perbaikan panjang tanpa menyisipkan paragraf tambahan yang mengulang isi."""

from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4

import pytest

from contracts.format_studio import SectionOutput, SectionRule
from compute_worker.service.format_studio.storage import StudioStore
from compute_worker.service.format_studio.writing import write_unit
from support_format_studio import SPEC, OUTPUT, EVIDENCE


class ParagraphProvider:
    """Mengganti batas model dengan dua respons untuk memeriksa penggantian paragraf secara nyata."""

    def __init__(self):
        """Mencatat request perbaikan tanpa mengganti logika penghitungan panjang backend."""
        self.requests = []

    async def invoke(self, stage, instruction, data, output_model, schema_id):
        """Menghasilkan unit pendek lalu paragraf pengganti sesuai skenario regresi."""
        self.requests.append(deepcopy(data))
        if len(self.requests) == 1:
            return SectionOutput.model_validate(dict(OUTPUT, points=[OUTPUT["points"][0],
                {"id": "accuracy", "text": "Evaluasi memeriksa akurasi prediksi pada kondisi pengujian sumber.",
                 "addresses": [], "evidence": [EVIDENCE]}]))
        text = ("Metode mempertahankan model dasar dalam kondisi tetap selama pelatihan sambil mengoptimalkan komponen adaptasi yang lebih kecil. "
                "Strategi ini mengurangi kebutuhan penyimpanan parameter yang perlu diperbarui. "
                "Efek terhadap memori dan akurasi perlu dibaca bersama pengaturan eksperimen sumber agar kesimpulan tidak diperluas ke kondisi yang belum diuji.")
        return SectionOutput.model_validate(dict(OUTPUT, points=[dict(OUTPUT["points"][0], text=text)]))


@pytest.mark.asyncio
async def test_short_unit_repair_replaces_one_paragraph_and_preserves_other_content(tmp_path):
    """Perbaikan unit pendek tidak menggabungkan paragraf lama dengan parafrasanya sebagai poin baru."""
    store = StudioStore(tmp_path)
    room = store.create(str(uuid4()))
    provider = ParagraphProvider()
    rule = SectionRule.model_validate(dict(SPEC["sections"][0], min_words=40, max_words=100))
    data = {"section_rule": rule.model_dump(), "key_points_for_this_part": ["Memory", "Accuracy"],
            "plan": {"key_points": ["Memory", "Accuracy"], "visual_ids": []},
            "previous_parts": [], "allowed_numeric_tokens": []}
    output = await write_unit(SimpleNamespace(store=store, provider=provider), room, {}, data, "idea:0", 0, rule)
    assert len(provider.requests) == 2 and provider.requests[1]["paragraph_to_expand"]["id"] == OUTPUT["points"][0]["id"]
    assert len(output.points) == 2
    assert output.points[1].text == "Evaluasi memeriksa akurasi prediksi pada kondisi pengujian sumber."
    assert "model dasar" in output.points[0].text
