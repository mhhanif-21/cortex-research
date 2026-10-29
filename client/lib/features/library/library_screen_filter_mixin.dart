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
    String? pipelineVersion = current.pipelineVersion;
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
            const SizedBox(height: 12),
            if (kind == 'format')
              _formatField(formats, pipelineVersion, (value) {
                setSheetState(() => pipelineVersion = value);
              }),
            const SizedBox(height: 12),
            if (kind == 'sort')
              _sortField(sort, (value) {
                setSheetState(() => sort = value);
              }),
            const SizedBox(height: 20),
            AppPrimaryButton(
              key: const ValueKey('library-apply-filters'),
              label: 'Apply filters',
              expand: true,
              onPressed: () => Navigator.of(sheetContext).pop(
                LibraryFilters(
                  keyword: current.keyword,
                  category: category,
                  pipelineVersion: pipelineVersion,
                  sort: sort,
                ),
              ),
            ),
          ],
        ),
      ),
    );
    if (applied != null) await viewModel.setFilters(applied);
  }

  /// Membangun pilihan kategori dari seluruh pustaka pengguna.
  Widget _categoryField(
    List<String> values,
    String? selected,
    ValueChanged<String?> onChanged,
  ) => DropdownButtonFormField<String?>(
    key: const ValueKey('library-category-filter'),
    initialValue: selected,
    decoration: const InputDecoration(labelText: 'Category'),
    items: <DropdownMenuItem<String?>>[
      const DropdownMenuItem<String?>(
        value: null,
        child: Text('All categories'),
      ),
      ...values.map(
        (value) => DropdownMenuItem<String?>(value: value, child: Text(value)),
      ),
    ],
    onChanged: onChanged,
  );

  /// Membangun pilihan format laporan dari seluruh pustaka pengguna.
  Widget _formatField(
    List<LibraryFormatOption> values,
    String? selected,
    ValueChanged<String?> onChanged,
  ) => DropdownButtonFormField<String?>(
    key: const ValueKey('library-report-format-filter'),
    initialValue: selected,
    decoration: const InputDecoration(labelText: 'Report format'),
    items: <DropdownMenuItem<String?>>[
      const DropdownMenuItem<String?>(value: null, child: Text('All formats')),
      ...values.map(
        (format) => DropdownMenuItem<String?>(
          value: format.pipelineVersion,
          child: Text(format.label),
        ),
      ),
    ],
    onChanged: onChanged,
  );

  /// Membangun pilihan urutan laporan.
  Widget _sortField(
    LibrarySortOrder selected,
    ValueChanged<LibrarySortOrder> onChanged,
  ) => DropdownButtonFormField<LibrarySortOrder>(
    key: const ValueKey('library-sort'),
    initialValue: selected,
    decoration: const InputDecoration(labelText: 'Sort by'),
    items: LibrarySortOrder.values
        .map(
          (order) => DropdownMenuItem<LibrarySortOrder>(
            value: order,
            child: Text(order.label),
          ),
        )
        .toList(growable: false),
    onChanged: (value) => onChanged(value ?? LibrarySortOrder.newest),
  );
}
