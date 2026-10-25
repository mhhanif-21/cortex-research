"""Regresi pemeriksaan AST docstring tanpa pengecualian baseline tersembunyi."""

from scripts.ci.check_cleanliness import collect_docstring_findings, iter_files
from scripts.ci import check_cleanliness as checker


def test_private_nested_and_conditional_entities_require_docstrings(tmp_path):
    """Mendeteksi fungsi privat, konstruktor, nested dan cabang bersyarat yang kosong."""
    source = tmp_path / "module.py"
    source.write_text(
        '"""Modul uji."""\n'
        'class _Private:\n'
        '    def __init__(self):\n'
        '        def inner():\n'
        '            return 1\n'
        '        self.value = inner()\n'
        'if True:\n'
        '    async def _conditional():\n'
        '        return 2\n'
    )
    findings = collect_docstring_findings(source)
    assert len(findings) == 4
    assert any("::_Private: docstring hilang" in item for item in findings)
    assert any("::_Private.__init__: docstring hilang" in item for item in findings)
    assert any("::_Private.__init__.inner: docstring hilang" in item for item in findings)
    assert any("::_conditional: docstring hilang" in item for item in findings)


def test_missing_module_blank_and_long_docstrings_are_reported(tmp_path):
    """Menolak modul tanpa docstring, docstring kosong dan penjelasan lebih dari dua baris."""
    source = tmp_path / "module.py"
    source.write_text('def empty():\n    """   """\n    return 1\n\ndef long():\n    """Satu.\n    Dua.\n    Tiga."""\n    return 2\n')
    findings = collect_docstring_findings(source)
    assert len(findings) == 3
    assert any("::<module>: docstring hilang" in item for item in findings)
    assert any("::empty: docstring hilang" in item for item in findings)
    assert any("::long: docstring melebihi dua baris" in item for item in findings)


def test_two_line_docstrings_and_non_entity_strings_are_accepted(tmp_path):
    """Menerima deklarasi dekorator valid tanpa menghitung literal biasa sebagai entitas."""
    source = tmp_path / "module.py"
    source.write_text(
        '"""Penjelasan modul.\nBaris kedua."""\n'
        'label = "literal bukan docstring"\n'
        'class Example:\n    """Kelas uji."""\n'
        '    @staticmethod\n    def run():\n        """Menjalankan operasi uji."""\n        return label\n'
    )
    assert collect_docstring_findings(source) == []


def test_scan_skips_generated_directories_and_accepts_explicit_files(tmp_path):
    """Mengabaikan build/cache dan mendukung target berkas langsung pada CLI."""
    valid = tmp_path / "valid.py"
    valid.write_text('"""Modul uji."""\n')
    for folder in ("build", "__pycache__", ".git"):
        ignored = tmp_path / folder
        ignored.mkdir()
        (ignored / "ignored.py").write_text("value = 1\n")
    assert iter_files([str(tmp_path)]) == [valid]
    assert iter_files([str(valid)]) == [valid]


def test_absolute_runtime_file_still_receives_docstring_checks(tmp_path, monkeypatch, capsys):
    """Memastikan path absolut dalam root runtime tidak melewati pemeriksaan docstring."""
    root = tmp_path / "contracts"
    root.mkdir()
    source = root / "missing.py"
    source.write_text("value = 1\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["check_cleanliness.py", str(source)])
    assert checker.main() == 1
    assert "docstring hilang" in capsys.readouterr().out
