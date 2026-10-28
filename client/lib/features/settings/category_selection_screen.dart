// Menyediakan dua tab pilihan kategori dengan satu draft dan penyimpanan final.
import 'package:flutter/material.dart';
import 'category_selection_draft.dart';
import 'settings_workflow_models.dart';
import 'selection_discard_dialog.dart';
import 'subcategory_selection_dialog.dart';

/// Mengedit seluruh pilihan akun tanpa menyimpan setiap perubahan checkbox.
class CategorySelectionScreen extends StatefulWidget {
  /// Mengikat katalog, baseline tersimpan dan satu operasi simpan final.
  const CategorySelectionScreen({
    super.key,
    required this.catalog,
    required this.initialKeys,
    required this.onSave,
  });
  final CategoryCatalog catalog;
  final Set<String> initialKeys;
  final Future<void> Function(List<String> keys) onSave;

  /// Membentuk state editor halaman yang terpisah dari Settings.
  @override
  State<CategorySelectionScreen> createState() =>
      _CategorySelectionScreenState();
}

/// Menjaga pencarian, draft, guard navigasi, dan status penyimpanan.
class _CategorySelectionScreenState extends State<CategorySelectionScreen> {
  late final CategorySelectionDraft _draft;
  String _query = '';
  String? _error;
  bool _saving = false;
  bool _confirming = false;

  /// Menyalin baseline dan seluruh key katalog pada saat editor dibuka.
  @override
  void initState() {
    super.initState();
    _draft = CategorySelectionDraft(
      initialKeys: widget.initialKeys,
      allowedKeys: {
        for (final group in widget.catalog.groups)
          for (final item in group.subcategories) item.key,
      },
    );
  }

  /// Meminta konfirmasi hanya bila draft berbeda dari pilihan tersimpan.
  Future<void> _back() async {
    if (_saving || _confirming) return;
    _confirming = true;
    final discard = !_draft.isDirty || await confirmSelectionDiscard(context);
    _confirming = false;
    if (mounted && discard) Navigator.of(context).pop(false);
  }

  /// Menerapkan working copy dialog hanya pada kategori yang dibuka.
  Future<void> _openGroup(CategoryCatalogGroup group) async {
    final selected = await showSubcategorySelectionDialog(
      context,
      group: group,
      selected: _draft.selected,
    );
    if (!mounted || selected == null) return;
    setState(() {
      _draft.applyGroup(
        group.subcategories.map((item) => item.key).toSet(),
        selected,
      );
      _error = null;
    });
  }

  /// Memvalidasi batas final sebelum menjalankan tepat satu request penyimpanan.
  Future<void> _save() async {
    if (_saving) return;
    final error = _draft.validationMessage;
    if (error != null) {
      setState(() => _error = error);
      return;
    }
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      await widget.onSave(_draft.selected.toList()..sort());
      if (mounted) Navigator.of(context).pop(true);
    } on Object catch (error) {
      if (mounted) {
        setState(() {
          _saving = false;
          _error = error is SettingsWorkflowFailure
              ? error.message
              : 'Settings could not be saved. Try again.';
        });
      }
    }
  }

  /// Menampilkan satu subkategori dengan identitas dan kategori induknya.
  Widget _option(
    CategoryCatalogGroup group,
    CategoryCatalogSubcategory item, {
    bool selectedTab = false,
  }) => selectedTab
      ? ListTile(
          key: ValueKey('selected-${item.key}'),
          title: Text(item.name),
          subtitle: Text('${item.arxivCategory} · ${group.name}'),
          trailing: IconButton(
            tooltip: 'Remove',
            icon: const Icon(Icons.close),
            onPressed: _saving
                ? null
                : () => setState(() {
                    _draft.toggle(item.key, false);
                    _error = null;
                  }),
          ),
        )
      : CheckboxListTile(
          key: ValueKey('search-${item.key}'),
          title: Text(item.name),
          subtitle: Text('${item.arxivCategory} · ${group.name}'),
          value: _draft.selected.contains(item.key),
          onChanged: _saving
              ? null
              : (value) => setState(() {
                  _draft.toggle(item.key, value ?? false);
                  _error = null;
                }),
        );

  /// Menyusun pencarian global dan daftar kategori utama tanpa daftar inline panjang.
  Widget _categories() {
    final query = _query.trim().toLowerCase();
    final results = <Widget>[];
    if (query.isNotEmpty) {
      for (final group in widget.catalog.groups) {
        for (final item in group.subcategories) {
          if ('${item.name} ${item.arxivCategory}'.toLowerCase().contains(
            query,
          )) {
            results.add(_option(group, item));
          }
        }
      }
    }
    return ListView(
      children: [
        Padding(
          padding: const EdgeInsets.all(16),
          child: TextField(
            key: const ValueKey('category-global-search'),
            decoration: const InputDecoration(
              labelText: 'Search all subcategories',
              prefixIcon: Icon(Icons.search),
            ),
            onChanged: (value) => setState(() => _query = value),
          ),
        ),
        if (query.isEmpty)
          for (final group in widget.catalog.groups)
            ListTile(
              key: ValueKey('category-group-${group.key}'),
              title: Text(group.name),
              trailing: const Icon(Icons.chevron_right),
              onTap: _saving ? null : () => _openGroup(group),
            ),
        if (query.isNotEmpty) ...results,
        if (query.isNotEmpty && results.isEmpty)
          const ListTile(title: Text('No matching subcategories.')),
      ],
    );
  }

  /// Menampilkan pilihan terkini dari draft yang sama dengan tab Categories.
  Widget _selected() {
    final items = <Widget>[
      for (final group in widget.catalog.groups)
        for (final item in group.subcategories)
          if (_draft.selected.contains(item.key))
            _option(group, item, selectedTab: true),
    ];
    return ListView(
      children: items.isEmpty
          ? [const ListTile(title: Text('No subcategories selected.'))]
          : items,
    );
  }

  /// Menyediakan tombol Save tetap pada kedua tab dan guard Back Android.
  @override
  Widget build(BuildContext context) => PopScope<bool>(
    canPop: !_draft.isDirty && !_saving,
    onPopInvokedWithResult: (didPop, _) {
      if (!didPop) _back();
    },
    child: DefaultTabController(
      length: 2,
      child: Scaffold(
        appBar: AppBar(
          title: const Text('Research subcategories'),
          leading: IconButton(
            tooltip: 'Back',
            icon: const Icon(Icons.arrow_back),
            onPressed: _back,
          ),
          bottom: const TabBar(
            tabs: [
              Tab(text: 'Categories'),
              Tab(text: 'Selected'),
            ],
          ),
        ),
        body: TabBarView(children: [_categories(), _selected()]),
        bottomNavigationBar: SafeArea(
          child: Padding(
            padding: EdgeInsets.fromLTRB(
              16,
              16,
              16,
              16 + MediaQuery.viewInsetsOf(context).bottom,
            ),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text(
                  '${_draft.count}/10 selected',
                  key: const ValueKey('category-draft-count'),
                ),
                if (_error != null)
                  Padding(
                    padding: const EdgeInsets.symmetric(vertical: 8),
                    child: Text(
                      _error!,
                      key: const ValueKey('category-selection-error'),
                    ),
                  ),
                FilledButton(
                  key: const ValueKey('category-selection-save'),
                  onPressed: _saving ? null : _save,
                  child: Text(_saving ? 'Saving…' : 'Save'),
                ),
              ],
            ),
          ),
        ),
      ),
    ),
  );
}
