"""Boundary provider terisolasi untuk menguji recovery tanpa menggunakan kuota Gemini."""

from copy import deepcopy
from contracts.format_studio import DialogueDecision, StudioPlan, SectionOutput, StudioReview
from compute_worker.service.gemini_stage_fallback import GeminiProviderExhaustedError
from tests.support_format_studio_review import semantic_review_response


SOURCE = {"id": "2401.00001v1", "title": "Fixture research", "source_hash": "sha256:test",
          "source_url": "https://arxiv.org/html/2401.00001v1", "visuals": [],
          "sections": [{"id": "s1", "heading": "Method", "text": "The method reduces training memory while preserving prediction accuracy."}]}
SPEC = {"name": "Compact", "language": "Indonesian", "instructions": "Explain the method",
        "sections": [{"id": "idea", "title": "Idea", "instructions": "Explain the method",
                      "required_topics": [], "min_words": 0, "max_words": 100,
                      "depends_on": [], "coverage_from": [], "figures": "never", "tables": "never"}], "length_rules": []}
EVIDENCE = {"evidence_id": "s1:e0"}
PLAN = {"sections": [{"section_id": "idea", "key_points": ["Memory"], "evidence": [EVIDENCE],
                      "visual_ids": [], "visual_reason": "Text-only format"}], "clarification_question": None}
OUTPUT = {"section_id": "idea", "points": [{"id": "idea_memory", "text": "Metode mengurangi memori pelatihan.",
           "addresses": [], "evidence": [EVIDENCE]}], "visual_ids": [], "visual_explanation": ""}


class FixtureSources:
    """Menyediakan satu sumber fixture tanpa mengganti algoritma backend."""

    def load(self, identifier):
        """Mengembalikan salinan sumber agar test tidak berbagi mutasi."""
        return deepcopy(SOURCE)

    def context(self, source):
        """Mengembalikan konteks fixture yang sama kepada pipeline produksi lokal."""
        return source


class FixtureProvider:
    """Mengganti hanya batas Gemini dengan keluaran terstruktur yang ditentukan skenario."""

    def __init__(self, fail_stage=None, decisions=None):
        """Mengikat kegagalan sementara dan urutan percakapan untuk test."""
        self.fail_stage = fail_stage
        self.decisions = list(decisions or [])
        self.calls = []
        self.ledger = []

    async def invoke(self, stage, instruction, data, output_model, schema_id, *, check=None):
        """Memungkinkan pengujian tahap yang dijalankan ulang sesudah restart."""
        self.calls.append(stage)
        if stage == self.fail_stage:
            raise GeminiProviderExhaustedError(())
        if stage == "studio_chat":
            payload = dict(self.decisions.pop(0))
            payload.setdefault("example_feedback", [])
            return DialogueDecision.model_validate(payload)
        if schema_id == "format-studio-section-review@3.0":
            result = output_model.model_validate(semantic_review_response(data))
            if check is not None:
                check(result)
            return result
        if stage == "studio_write" and schema_id == "format-studio-batch-write@1.0":
            batch_rules = data.get("batch_section_rules", [])
            sections = []
            for rule in batch_rules:
                sec_payload = deepcopy(OUTPUT)
                sec_payload["section_id"] = rule["id"]
                sections.append(sec_payload)
            return output_model.model_validate({"sections": sections or [deepcopy(OUTPUT)]})
        payload = {"studio_plan": PLAN, "studio_write": OUTPUT,
                   "studio_evaluate": {"findings": [], "assessment": "Grounded"}}[stage]
        return output_model.model_validate(deepcopy(payload))
