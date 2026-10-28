// Memisahkan pilihan tersimpan dan draft kategori tanpa mutasi server.
import 'package:flutter/foundation.dart';

/// Menjaga pilihan unik serta membandingkan perubahan terhadap baseline editor.
class CategorySelectionDraft {
  /// Menyalin baseline agar perubahan editor tidak memutasi milik pemanggil.
  CategorySelectionDraft({
    required Set<String> initialKeys,
    required Set<String> allowedKeys,
  }) : _baseline = Set<String>.unmodifiable(initialKeys),
       _allowed = Set<String>.unmodifiable(allowedKeys),
       _selected = Set<String>.of(initialKeys) {
    if (!_allowed.containsAll(_selected)) {
      throw ArgumentError('Selection contains unknown subcategories.');
    }
  }

  final Set<String> _baseline;
  final Set<String> _allowed;
  final Set<String> _selected;

  /// Mengembalikan snapshot yang tidak dapat dimutasi dari luar editor.
  Set<String> get selected => Set<String>.unmodifiable(_selected);

  /// Menghitung pilihan unik tanpa membatasi perubahan draft sementara.
  int get count => _selected.length;

  /// Memeriksa perubahan himpunan; urutan pilihan tidak dianggap perubahan.
  bool get isDirty => !setEquals(_baseline, _selected);

  /// Memvalidasi batas hanya untuk penyimpanan final halaman kategori.
  String? get validationMessage => count == 0
      ? 'Select at least one subcategory.'
      : count > 10
      ? 'You selected $count subcategories. Select at most 10.'
      : null;

  /// Mengubah satu pilihan lokal tanpa menyimpan pengaturan akun.
  void toggle(String key, bool selected) {
    if (!_allowed.contains(key)) throw ArgumentError('Unknown subcategory.');
    if (selected) {
      _selected.add(key);
    } else {
      _selected.remove(key);
    }
  }

  /// Membuat working copy dialog dari draft halaman terkini.
  CategorySelectionDraft forGroup(Set<String> groupKeys) {
    if (!_allowed.containsAll(groupKeys)) {
      throw ArgumentError('Unknown category.');
    }
    return CategorySelectionDraft(
      initialKeys: _selected.intersection(groupKeys),
      allowedKeys: groupKeys,
    );
  }

  /// Menerapkan OK dialog hanya pada kategori yang dibuka.
  void applyGroup(Set<String> groupKeys, Set<String> selectedKeys) {
    if (!_allowed.containsAll(groupKeys) ||
        !groupKeys.containsAll(selectedKeys)) {
      throw ArgumentError('Selection does not belong to this category.');
    }
    _selected.removeAll(groupKeys);
    _selected.addAll(selectedKeys);
  }
}
