// Menampilkan pilihan satu kategori sebagai working copy yang belum disimpan.
import 'package:flutter/material.dart';
import 'category_selection_draft.dart';
import 'settings_workflow_models.dart';
import 'selection_discard_dialog.dart';

/// Membuka editor tengah layar tanpa mengirim perubahan ke server.
Future<Set<String>?> showSubcategorySelectionDialog(
  BuildContext context, {
  required CategoryCatalogGroup group,
  required Set<String> selected,
}) => showDialog<Set<String>>(
  context: context,
  barrierDismissible: false,
  builder: (_) => SubcategorySelectionDialog(group: group, selected: selected),
);

/// Menjaga pilihan sementara sampai pengguna menekan OK atau membuangnya.
class SubcategorySelectionDialog extends StatefulWidget {
  /// Mengikat kategori dan snapshot pilihan ketika dialog dibuka.
  const SubcategorySelectionDialog({
    super.key,
    required this.group,
    required this.selected,
  });
  final CategoryCatalogGroup group;
  final Set<String> selected;

  /// Membentuk state editor dialog yang terisolasi dari halaman induk.
  @override
  State<SubcategorySelectionDialog> createState() =>
      _SubcategorySelectionDialogState();
}

/// Mengelola guard Back serta daftar checkbox yang dapat digulir.
class _SubcategorySelectionDialogState
    extends State<SubcategorySelectionDialog> {
  late final CategorySelectionDraft _draft;
  bool _confirming = false;

  /// Menyalin hanya pilihan dalam kategori yang sedang dibuka.
  @override
  void initState() {
    super.initState();
    final keys = widget.group.subcategories.map((item) => item.key).toSet();
    _draft = CategorySelectionDraft(
      initialKeys: widget.selected.intersection(keys),
      allowedKeys: keys,
    );
  }

  /// Mempertahankan working copy bila pengguna membatalkan konfirmasi.
  Future<void> _back() async {
    if (_confirming) return;
    _confirming = true;
    final discard = !_draft.isDirty || await confirmSelectionDiscard(context);
    _confirming = false;
    if (mounted && discard) Navigator.of(context).pop();
  }

  /// Mengembalikan pilihan lokal kepada induk; batas sepuluh bukan guard dialog.
  @override
  Widget build(BuildContext context) => PopScope<Set<String>>(
    canPop: !_draft.isDirty,
    onPopInvokedWithResult: (didPop, _) {
      if (!didPop) _back();
    },
    child: Dialog(
      child: ConstrainedBox(
        constraints: BoxConstraints(
          maxWidth: 520,
          maxHeight: MediaQuery.sizeOf(context).height * .8,
        ),
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                widget.group.name,
                style: Theme.of(context).textTheme.titleLarge,
              ),
              const SizedBox(height: 12),
              Flexible(
                child: ListView.builder(
                  shrinkWrap: true,
                  itemCount: widget.group.subcategories.length,
                  itemBuilder: (context, index) {
                    final item = widget.group.subcategories[index];
                    return CheckboxListTile(
                      key: ValueKey('subcategory-option-${item.key}'),
                      title: Text(item.name),
                      subtitle: Text(item.arxivCategory),
                      value: _draft.selected.contains(item.key),
                      onChanged: (value) => setState(
                        () => _draft.toggle(item.key, value ?? false),
                      ),
                    );
                  },
                ),
              ),
              const SizedBox(height: 12),
              Wrap(
                alignment: WrapAlignment.end,
                spacing: 12,
                runSpacing: 8,
                children: [
                  TextButton(
                    key: const ValueKey('subcategory-back'),
                    onPressed: _back,
                    child: const Text('Back'),
                  ),
                  FilledButton(
                    key: const ValueKey('subcategory-ok'),
                    onPressed: () => Navigator.of(context).pop(_draft.selected),
                    child: const Text('OK'),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    ),
  );
}
