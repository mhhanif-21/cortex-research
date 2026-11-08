"""Regresi aturan format yang harus eksplisit dan dapat diperiksa oleh backend."""

import pytest
from uuid import uuid4
from pydantic import ValidationError
from contracts.api.v1.format_studio_responses import StudioRoomResponse
from contracts.format_studio import (
    STUDIO_OUTPUT_MODELS, DialogueDecision, FormatSpecification, SectionRule, StudioBatchWriteOutput,
)
from contracts.format_studio_identity import canonical_hash
from core_service.api.format_studio import public_room
from persistence.format_studio import empty_room


def section(identifier="problem", **changes):
    """Membentuk aturan lengkap untuk skenario kontrak tanpa provider nyata."""
    return dict(id=identifier, title="Problem", instructions="Explain the source problem",
                required_topics=[], min_words=20, max_words=60, depends_on=[], coverage_from=[],
                figures="never", tables="never", **changes)


def test_explicit_word_ranges_cannot_fall_back_to_invented_defaults():
    """Menolak jawaban model yang menghilangkan batas panjang instruksi pengguna."""
    payload = section()
    payload.pop("max_words")
    with pytest.raises(ValidationError):
        SectionRule.model_validate(payload)


@pytest.mark.parametrize("changes", [
    {"sections": [section(), section()]},
    {"sections": [dict(section(), depends_on=["solution"])]},
    {"sections": [dict(section(), min_words=100, max_words=50)]},
    {"length_rules": [{"longer_section": "missing", "shorter_section": "problem", "minimum_ratio": 2}]},
])
def test_invalid_dependencies_and_ranges_are_rejected(changes):
    """Menolak format ambigu secara struktur sebelum memanggil generasi."""
    with pytest.raises(ValidationError):
        FormatSpecification.model_validate(dict(name="Test", instructions="Test", sections=[section()]) | changes)


def test_two_formats_have_independent_reusable_rules():
    """Menerima hubungan bagian valid tanpa memasukkan fakta paper contoh."""
    spec = FormatSpecification.model_validate({
        "name": "Problem Solution", "instructions": "Answer each problem", "sections": [
            section(), dict(section("solution"), depends_on=["problem"], max_words=200),
        ], "length_rules": [{"longer_section": "solution", "shorter_section": "problem", "minimum_ratio": 2}],
    })
    assert spec.length_rules[0].minimum_ratio == 2


def test_ratio_budget_keeps_later_section_feasible_without_mutating_the_format():
    """Rentang bagian awal dipilih di dalam batas user agar bagian berikutnya masih dapat memenuhi rasio."""
    spec = FormatSpecification.model_validate({"name": "Ratio", "instructions": "Answer all problems", "sections": [
        dict(section(), min_words=80, max_words=120), dict(section("solution"), min_words=100, max_words=200),
    ], "length_rules": [{"longer_section": "solution", "shorter_section": "problem", "minimum_ratio": 2}]})
    assert spec.word_limits() == {"problem": 100, "solution": 200}
    assert spec.sections[0].max_words == 120


def test_backwards_and_transitively_impossible_ratios_are_rejected():
    """Menolak dependensi panjang ke bagian mendatang dan kontradiksi rasio lintas beberapa bagian."""
    rules = [{"shorter_section": "problem", "longer_section": "solution", "minimum_ratio": 2}]
    with pytest.raises(ValidationError, match="earlier shorter"):
        FormatSpecification.model_validate({"name": "Invalid order", "instructions": "Explain", "sections": [
            section("solution"), section(),
        ], "length_rules": rules})
    rules.append({"shorter_section": "solution", "longer_section": "evidence", "minimum_ratio": 2})
    with pytest.raises(ValidationError, match="combined length"):
        FormatSpecification.model_validate({"name": "Invalid chain", "instructions": "Explain", "sections": [
            dict(section(), min_words=60, max_words=100), dict(section("solution"), max_words=200),
            dict(section("evidence"), max_words=200),
        ], "length_rules": rules})


def written_section(identifier="idea", visuals=()):
    """Membentuk keluaran bagian valid untuk skenario batch tanpa memanggil provider."""
    return {"section_id": identifier, "points": [{"id": f"{identifier}_one", "text": "Paragraf uraian.",
            "addresses": [], "evidence": [{"evidence_id": "s1:e0"}]}],
            "visual_ids": list(visuals), "visual_explanation": ""}


def test_legacy_specification_keeps_identical_dump_and_hash_after_contract_extension():
    """Revisi lama tanpa field baru harus menghasilkan hash yang sama agar laporan custom lama tetap dapat dibuat."""
    legacy = {"name": "Legacy", "language": "Indonesian", "instructions": "Explain",
              "sections": [section(), section("solution")], "length_rules": []}
    parsed = FormatSpecification.model_validate(legacy)
    assert parsed.model_dump() == legacy
    assert canonical_hash(parsed.model_dump()) == canonical_hash(legacy)


def test_description_and_overview_are_aliases_of_stored_instructions():
    """Nama description dan overview diterima, tetapi penyimpanan tetap memakai field instructions."""
    payload = section()
    payload["description"] = payload.pop("instructions")
    parsed = FormatSpecification.model_validate({"name": "Alias", "overview": "General style", "sections": [payload]})
    dumped = parsed.model_dump()
    assert dumped["instructions"] == "General style"
    assert dumped["sections"][0]["instructions"] == "Explain the source problem"
    assert "description" not in dumped["sections"][0] and "overview" not in dumped


def test_user_notes_are_persisted_only_when_present():
    """Catatan pengguna tersimpan per bagian dan dihilangkan dari dump ketika kosong."""
    noted = FormatSpecification.model_validate({"name": "Notes", "instructions": "Explain", "sections": [
        section(user_notes="Focus on the comparison table"), section("solution")]})
    first, second = noted.model_dump()["sections"]
    assert first["user_notes"] == "Focus on the comparison table"
    assert "user_notes" not in second


def test_optional_policies_default_but_word_range_stays_mandatory():
    """Kebijakan visual dan daftar relasi boleh dihilangkan model, sedangkan batas kata tetap wajib."""
    minimal = {"id": "idea", "title": "Idea", "instructions": "Explain", "min_words": 0, "max_words": 100}
    rule = SectionRule.model_validate(minimal)
    assert (rule.figures, rule.tables, rule.depends_on, rule.coverage_from, rule.required_topics) == ("auto", "auto", [], [], [])
    with pytest.raises(ValidationError):
        SectionRule.model_validate({key: value for key, value in minimal.items() if key != "min_words"})


def test_dialogue_decision_accepts_targeted_sections_and_summary():
    """Intent preview dapat menunjuk bagian tertentu dan memperbarui ringkasan memori percakapan."""
    decision = DialogueDecision.model_validate({"intent": "preview", "reply": "Baik", "example_feedback": [],
        "target_section_ids": ["idea", "solution"], "updated_conversation_summary": "User wants two sections."})
    assert decision.target_section_ids == ["idea", "solution"]
    assert DialogueDecision.model_validate({"intent": "discuss", "reply": "Halo", "example_feedback": []}).target_section_ids == []


@pytest.mark.parametrize("changes", [
    {"target_section_ids": ["idea", "idea"]},
    {"target_section_ids": ["Bad Id"]},
    {"intent": "discuss", "target_section_ids": ["idea"]},
    {"updated_conversation_summary": "x" * 1501},
])
def test_dialogue_decision_rejects_invalid_targets_and_oversized_summary(changes):
    """Menolak target ganda, ID tidak valid, target pada intent tanpa generasi dan ringkasan berlebih."""
    with pytest.raises(ValidationError):
        DialogueDecision.model_validate({"intent": "preview", "reply": "Baik", "example_feedback": []} | changes)


def test_batch_write_output_is_registered_and_validates_uniqueness():
    """Batch menerima satu sampai tiga bagian unik dan menolak visual yang dipakai dua bagian."""
    assert STUDIO_OUTPUT_MODELS["format-studio-batch-write@1.0"] is StudioBatchWriteOutput
    batch = StudioBatchWriteOutput.model_validate({"sections": [written_section("idea", ["fig1"]), written_section("solution", ["tab1"])]})
    assert [item.section_id for item in batch.sections] == ["idea", "solution"]
    for invalid in ([], [written_section("a"), written_section("a")],
                    [written_section("a", ["fig1"]), written_section("b", ["fig1"])],
                    [written_section(name) for name in ("a", "b", "c", "d")]):
        with pytest.raises(ValidationError):
            StudioBatchWriteOutput.model_validate({"sections": invalid})


def test_public_room_keeps_specification_snapshot_only_on_latest_artifact_message():
    """Payload polling hanya membawa snapshot artefak terbaru dan menolak jenis artefak tidak dikenal."""
    room = empty_room(uuid4(), uuid4())
    room["messages"] = [
        {"role": "assistant", "text": "v1", "artifact_type": "format_draft", "spec_version": 1,
         "specification_snapshot": {"name": "One"}, "updated_sections": ["idea"]},
        {"role": "user", "text": "change it"},
        {"role": "assistant", "text": "v2", "artifact_type": "format_draft", "spec_version": 2,
         "specification_snapshot": {"name": "Two"}, "updated_sections": ["idea"]},
    ]
    payload = StudioRoomResponse.model_validate(public_room(room)).model_dump(exclude_unset=True)
    first, _, last = payload["messages"]
    assert "specification_snapshot" not in first and first["artifact_type"] == "format_draft" and first["spec_version"] == 1
    assert last["specification_snapshot"] == {"name": "Two"}
    assert "specification_snapshot" in room["messages"][0]
    room["messages"][0]["artifact_type"] = "unknown_artifact"
    with pytest.raises(ValidationError):
        StudioRoomResponse.model_validate(public_room(room))
