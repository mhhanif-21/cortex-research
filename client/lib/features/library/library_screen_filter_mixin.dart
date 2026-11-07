// Mengelola lembar filter kategori, format, dan urutan pada layar pustaka.
part of 'library_screen.dart';

mixin _LibraryFilterStateMixin on State<LibraryScreen> {
  LibraryViewModel get viewModel;

  /// Menampilkan lembar filter gabungan dan mengirim hasilnya ke repositori.
  Future<void> _showFilterSheet(BuildContext context, String kind) async {
    final current = viewModel.state.filters;
    final categories = viewModel.categories;
    final formats = viewModel.formats;

    String? category = current.category;
    String? pipelineVersion = current.formatId ?? current.pipelineVersion;
    var sort = current.sort;

    final applied = await showAppSheet<LibraryFilters>(
      context,
      title: kind == 'category'
          ? 'Category'
          : kind == 'format'
          ? 'Report format'
          : 'Sort by',
      builder: (sheetContext) => StatefulBuilder(
        builder: (context, setSheetState) => Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: <Widget>[
            if (kind == 'category')
              _categoryField(categories, category, (value) {
                setSheetState(() => category = value);
              }),
            if (kind == 'format')
              _formatField(formats, pipelineVersion, (value) {
                setSheetState(() => pipelineVersion = value);
              }),
            if (kind == 'sort')
              _sortField(sort, (value) {
                setSheetState(() => sort = value);
              }),
            const SizedBox(height: 20),
            AppPrimaryButton(
              key: const ValueKey('library-apply-filters'),
              label: 'Apply filters',
              expand: true,
              onPressed: () {
                LibraryFormatOption? selected;
                for (final option in formats) {
                  if ((option.formatId ?? option.pipelineVersion) ==
                      pipelineVersion) {
                    selected = option;
                  }
                }
                final retain =
                    pipelineVersion != null &&
                    pipelineVersion ==
                        (current.formatId ?? current.pipelineVersion);
                Navigator.of(sheetContext).pop(
                  LibraryFilters(
                    keyword: current.keyword,
                    category: category,
                    pipelineVersion:
                        selected?.pipelineVersion ??
                        (retain ? current.pipelineVersion : null),
                    formatId:
                        selected?.formatId ??
                        (retain ? current.formatId : null),
                    sort: sort,
                  ),
                );
              },
            ),
            TextButton(
              onPressed: () => Navigator.of(sheetContext).pop(),
              child: const Text('Cancel'),
            ),
          ],
        ),
      ),
    );
    if (applied != null) await viewModel.setFilters(applied);
  }

  /// Menyediakan daftar pilihan tunggal yang langsung terlihat dalam lembar filter.
  Widget _choices<T>(
    List<(T, String)> choices,
    T selected,
    ValueChanged<T> onChanged,
  ) => ConstrainedBox(
    constraints: BoxConstraints(
      maxHeight: MediaQuery.sizeOf(context).height * .5,
    ),
    child: SingleChildScrollView(
      child: Column(
        children: [
          for (final choice in choices)
            ListTile(
              title: Text(choice.$2),
              leading: Icon(
                choice.$1 == selected
                    ? Icons.radio_button_checked
                    : Icons.radio_button_off,
              ),
              onTap: () => onChanged(choice.$1),
            ),
        ],
      ),
    ),
  );

  /// Menampilkan kategori utama termasuk pilihan tanpa pembatasan.
  Widget _categoryField(
    List<String> values,
    String? selected,
    ValueChanged<String?> onChanged,
  ) => _choices<String?>(
    [(null, 'All categories'), for (final value in values) (value, value)],
    selected,
    onChanged,
  );

  /// Menampilkan format yang tersedia tanpa dropdown bertingkat.
  Widget _formatField(
    List<LibraryFormatOption> values,
    String? selected,
    ValueChanged<String?> onChanged,
  ) => _choices<String?>(
    [
      (null, 'All formats'),
      for (final value in values)
        (value.formatId ?? value.pipelineVersion, value.label),
    ],
    selected,
    onChanged,
  );

  /// Menampilkan urutan laporan dengan pilihan aktif yang eksplisit.
  Widget _sortField(
    LibrarySortOrder selected,
    ValueChanged<LibrarySortOrder> onChanged,
  ) => _choices<LibrarySortOrder>(
    [for (final value in LibrarySortOrder.values) (value, value.label)],
    selected,
    onChanged,
  );
}
