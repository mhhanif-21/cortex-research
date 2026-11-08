"""Batas jaringan deterministik untuk menguji alur backend Studio dengan PostgreSQL nyata."""

from copy import deepcopy
import json
import time

from contracts.arxiv import parse_arxiv_reference
from compute_worker.service.format_studio.provider import StudioProvider
from compute_worker.service.format_studio.sources import StudioSources
from compute_worker.service.gemini_stage_fallback import GeminiStageResponse
from tests.support_format_studio_review import semantic_review_response

SPECIFICATION = {
    "name": "Method brief", "language": "Indonesian", "instructions": "Explain the grounded method",
    "sections": [{"id": "method", "title": "Method", "instructions": "Explain memory and accuracy",
                  "required_topics": ["memory", "accuracy"], "min_words": 20, "max_words": 100,
                  "depends_on": [], "coverage_from": [], "figures": "never", "tables": "never"}],
    "length_rules": [],
}
SOURCE = {"id": "2401.00001v1", "title": "A memory-efficient method", "source_hash": "sha256:" + "a" * 64,
          "source_url": "https://arxiv.org/html/2401.00001v1", "visuals": [],
          "sections": [{"id": "s1", "heading": "Method", "text": "The method reduces training memory while preserving prediction accuracy. It uses a fixed base model and a small adaptation component. Evaluation compares memory requirements and prediction quality under the tested setting."}]}


class BoundarySources:
    """Mengganti arXiv saja, sementara mesin dan checkpoint tetap berjalan sebenarnya."""

    def __init__(self, room=None, store=None):
        """Mengikat snapshot test pada room durable atau sumber laporan biasa."""
        self.room = room
        self.sources = room.setdefault("sources", {}) if room is not None else {}

    async def attach(self, reference):
        """Menggunakan parser produksi dan menyimpan sumber yang dipilih dalam scope room."""
        parsed = parse_arxiv_reference(reference)
        identifier = parsed.identifier + (parsed.revision or "v1")
        source = deepcopy(SOURCE) | {"id": identifier}
        self.sources[identifier] = source
        return source

    def load(self, identifier):
        """Membaca sumber yang sudah dilampirkan, tanpa menyuntik hasil generasi."""
        return self.sources[identifier]

    def context(self, source):
        """Memakai pengikatan evidence catalog yang sama dengan sumber produksi."""
        return StudioSources.context(self, source)


class BoundaryTransport:
    """Menyediakan respons eksternal untuk kontrol alur, bukan mengukur kualitas Gemini nyata."""

    def __init__(self, *, fail_write_once=False):
        """Mengikat satu kegagalan kuota untuk membuktikan kebijakan resume dan restart."""
        self.calls = []
        self.fail_write_once = fail_write_once
        self.specification = deepcopy(SPECIFICATION)
        self.now = time.time()

    async def __call__(self, model, request, timeout):
        """Mengganti transport REST sementara validator dan fallback produksi tetap dipakai."""
        schema = request["trusted_prompt"]["output_schema_id"]
        self.calls.append(schema)
        data = request["untrusted_input"]
        if schema == "format-studio-dialogue@1.0":
            text = data["messages"][-1]["text"]
            intent = "revise" if text.startswith("Design") else "preview" if text.startswith("Try") else "summarize" if text.startswith("Summary") else "publish"
            payload = {"intent": intent, "reply": "Aturan diproses sesuai pesan pengguna.",
                       "specification": self.specification if intent == "revise" else None, "example_feedback": []}
        elif schema == "format-studio-plan@1.0":
            payload = {"sections": [{"section_id": section["id"], "key_points": ["Memory and accuracy"],
                "evidence": [{"evidence_id": "s1:e0"}],
                "visual_ids": [visual["id"] for visual in data["source"]["visuals"]
                               if section["figures" if visual["kind"] == "figure" else "tables"] != "never"],
                "visual_reason": "The source architecture and measurements explain the method"}
                for section in data["specification"]["sections"]], "clarification_question": None}
        elif schema == "format-studio-batch-write@1.0":
            if self.fail_write_once:
                self.fail_write_once = False
                return GeminiStageResponse(status_code=429)
            sections = []
            for sec_rule in data.get("batch_section_rules", []):
                sec_plan = next((p for p in data.get("plans", []) if p["section_id"] == sec_rule["id"]), None) or {}
                sections.append({
                    "section_id": sec_rule["id"],
                    "points": [{"id": f"{sec_rule['id']}_point1",
                        "text": "Metode mengurangi kebutuhan memori pelatihan dengan mempertahankan model dasar tetap dan melatih komponen adaptasi kecil. Pengujian membandingkan kebutuhan memori serta kualitas prediksi pada pengaturan eksperimen yang diuji, sehingga manfaat di luar kondisi tersebut belum dapat dipastikan.",
                        "addresses": [], "evidence": [{"evidence_id": "s1:e0"}]}],
                    "visual_ids": sec_plan.get("visual_ids", []),
                    "visual_explanation": (
                        "Gambar memperlihatkan komponen adaptasi pada model dasar, sedangkan tabel menyajikan hasil pengukuran pada pengaturan eksperimen sumber."
                        if sec_plan.get("visual_ids") else ""
                    )
                })
            payload = {"sections": sections}
        elif schema == "format-studio-section@1.0":
            if self.fail_write_once:
                self.fail_write_once = False
                return GeminiStageResponse(status_code=429)
            payload = {"section_id": data["section_rule"]["id"], "points": [{"id": "method_memory",
                "text": "Metode mengurangi kebutuhan memori pelatihan dengan mempertahankan model dasar tetap dan melatih komponen adaptasi kecil. Pengujian membandingkan kebutuhan memori serta kualitas prediksi pada pengaturan eksperimen yang diuji, sehingga manfaat di luar kondisi tersebut belum dapat dipastikan.",
                "addresses": data["required_response_point_ids"], "evidence": [{"evidence_id": "s1:e0"}]}],
                "visual_ids": data["plan"]["visual_ids"], "visual_explanation": (
                    "Gambar memperlihatkan komponen adaptasi pada model dasar, sedangkan tabel menyajikan hasil pengukuran pada pengaturan eksperimen sumber."
                    if data["plan"]["visual_ids"] else "")}
        elif schema == "format-studio-section-review@3.0":
            payload = semantic_review_response(data)
        else:
            payload = {"findings": [], "assessment": "Evidence-bound boundary fixture"}
        return GeminiStageResponse(status_code=200, body=json.dumps(payload))


def provider_factory(transport):
    """Memastikan pengujian deterministik tetap melalui adapter Flash-Lite saja."""
    return lambda: StudioProvider(transport=transport, api_key="fixture-provider-credential", clock=lambda: transport.now)
