// Mengelola lembar filter kategori dan format laporan pada layar pustaka.
part of 'library_screen.dart';

mixin _LibraryFilterStateMixin on State<LibraryScreen> {
  LibraryViewModel get viewModel;

  /// Mengirim kombinasi dua filter pustaka ke repositori.
  Future<void> _showFilterSheet(BuildContext context) async {
    final current = viewModel.state.filters;
    String? category = current.category;
    String? pipelineVersion = current.pipelineVersion;
    final result = await showModalBottomSheet<LibraryFilters>(
      context: context,
      isScrollControlled: true,
      builder: (sheetContext) => StatefulBuilder(
        builder: (context, setSheetState) => Padding(
          padding: EdgeInsets.fromLTRB(
            20,
            20,
            20,
            MediaQuery.of(context).viewInsets.bottom + 24,
          ),
          child: ListView(
            shrinkWrap: true,
            children: <Widget>[
              Row(
                children: <Widget>[
                  Text(
                    'Filter reports',
                    style: Theme.of(context).textTheme.titleLarge,
                  ),
                  const Spacer(),
                  IconButton(
                    tooltip: 'Close filters',
                    onPressed: () => Navigator.of(sheetContext).pop(),
                    icon: const Icon(Icons.close),
                  ),
                ],
              ),
              const SizedBox(height: 12),
              _filterDropdown(
                label: 'Category',
                values: viewModel.categories,
                selected: category,
                onChanged: (value) => setSheetState(() => category = value),
              ),
              const SizedBox(height: 12),
              DropdownButtonFormField<String?>(
                key: const ValueKey('library-report-format-filter'),
                initialValue: pipelineVersion,
                decoration: const InputDecoration(labelText: 'Report format'),
                items: <DropdownMenuItem<String?>>[
                  const DropdownMenuItem<String?>(
                    value: null,
                    child: Text('All formats'),
                  ),
                  ...viewModel.formats.map(
                    (format) => DropdownMenuItem<String?>(
                      value: format.pipelineVersion,
                      child: Text(format.label),
                    ),
                  ),
                ],
                onChanged: (value) =>
                    setSheetState(() => pipelineVersion = value),
              ),
              const SizedBox(height: 20),
              FilledButton(
                key: const ValueKey('library-apply-filters'),
                onPressed: () => Navigator.of(sheetContext).pop(
                  LibraryFilters(
                    keyword: current.keyword,
                    category: category,
                    pipelineVersion: pipelineVersion,
                  ),
                ),
                child: const Text('Apply filters'),
              ),
            ],
          ),
        ),
      ),
    );
    if (result != null) viewModel.setFilters(result);
  }

  /// Menampilkan satu opsi kategori dengan pilihan untuk seluruh pustaka.
  Widget _filterDropdown({
    required String label,
    required List<String> values,
    required String? selected,
    required ValueChanged<String?> onChanged,
  }) => DropdownButtonFormField<String?>(
    key: const ValueKey('library-category-filter'),
    initialValue: selected,
    decoration: InputDecoration(labelText: label),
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
}
