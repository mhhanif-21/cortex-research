"""Regresi aturan format yang harus eksplisit dan dapat diperiksa oleh backend."""

import pytest
from pydantic import ValidationError
from contracts.format_studio import FormatSpecification, SectionRule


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
