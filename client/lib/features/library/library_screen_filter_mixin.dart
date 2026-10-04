// Bagian logika filter, kategori, dialog rating, dan lembar filter layar pustaka.
part of 'library_screen.dart';

mixin _LibraryFilterStateMixin on State<LibraryScreen> {
  LibraryViewModel get viewModel;

  bool _onlyHighRated = false;

  // ── Category chip selection ─────────────────────────────────────────────────

  final Set<String> _selectedCategories = {};

  void _toggleCategory(String category) {
    HapticFeedback.selectionClick();
    setState(() {
      if (_selectedCategories.contains(category)) {
        _selectedCategories.remove(category);
      } else {
        _selectedCategories.add(category);
      }
    });
    final next = _selectedCategories.isEmpty ? null : _selectedCategories.first;
    viewModel.setFilters(LibraryFilters(
      keyword: viewModel.state.filters.keyword,
      category: _selectedCategories.length == 1 ? next : null,
      relevanceTag: viewModel.state.filters.relevanceTag,
      contributionType: viewModel.state.filters.contributionType,
      dateFromUtc: viewModel.state.filters.dateFromUtc,
      dateToUtc: viewModel.state.filters.dateToUtc,
      minimumRating: _onlyHighRated ? 8 : viewModel.state.filters.minimumRating,
    ));
  }

  void _applyHighRatedSwitch(bool value) {
    HapticFeedback.selectionClick();
    setState(() => _onlyHighRated = value);
    viewModel.setFilters(LibraryFilters(
      keyword: viewModel.state.filters.keyword,
      category: viewModel.state.filters.category,
      relevanceTag: viewModel.state.filters.relevanceTag,
      contributionType: viewModel.state.filters.contributionType,
      dateFromUtc: viewModel.state.filters.dateFromUtc,
      dateToUtc: viewModel.state.filters.dateToUtc,
      minimumRating: value ? 8 : null,
    ));
  }

  // ── Humanizers ──────────────────────────────────────────────────────────────

  String _humanizeCategory(String category) {
    return switch (category.toLowerCase()) {
      'machine-learning' || 'cs.lg' => 'Machine Learning',
      'computer-vision' || 'cs.cv' => 'Computer Vision',
      'nlp' || 'cs.cl' => 'NLP',
      'ai' || 'cs.ai' || 'artificial-intelligence' => 'AI',
      'information-retrieval' || 'cs.ir' => 'Information Retrieval',
      'statistical-ml' || 'stat.ml' => 'Statistical ML',
      _ => category
          .replaceAll('-', ' ')
          .split(' ')
          .map((w) => w.isEmpty ? '' : '${w[0].toUpperCase()}${w.substring(1)}')
          .join(' '),
    };
  }

  // ── Rating dialog ────────────────────────────────────────────────────────────

  Future<void> _showRatingDialog(BuildContext context, String reportId) async {
    final controller = TextEditingController();
    final value = await showDialog<int>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        backgroundColor: AppColors.surface,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(14),
          side: const BorderSide(color: AppColors.border),
        ),
        title: Text(
          'Beri rating 1-10',
          style: GoogleFonts.sourceSerif4(
            fontSize: 18,
            fontWeight: FontWeight.w600,
            color: AppColors.ink,
          ),
        ),
        content: TextField(
          key: const ValueKey('library-rating-input'),
          controller: controller,
          keyboardType: TextInputType.number,
          autofocus: true,
          decoration: const InputDecoration(labelText: 'Rating'),
        ),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(),
            child: const Text('Batal'),
          ),
          FilledButton(
            key: const ValueKey('library-rating-save'),
            onPressed: () => Navigator.of(dialogContext)
                .pop(int.tryParse(controller.text.trim())),
            child: const Text('Simpan'),
          ),
        ],
      ),
    );
    controller.dispose();
    if (value != null) await viewModel.rateReport(reportId, value);
  }

  // ── Filter bottom sheet ──────────────────────────────────────────────────────

  Future<void> _showFilterSheet(BuildContext context) async {
    final current = viewModel.state.filters;
    final keyword = TextEditingController(text: current.keyword);
    final from = TextEditingController(text: _dateLabel(current.dateFromUtc));
    final to = TextEditingController(text: _dateLabel(current.dateToUtc));
    String? category = current.category;
    String? relevanceTag = current.relevanceTag;
    String? contributionType = current.contributionType;
    int? minimumRating = current.minimumRating;

    final result = await showModalBottomSheet<LibraryFilters>(
      context: context,
      isScrollControlled: true,
      backgroundColor: AppColors.surface,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
        side: BorderSide(color: AppColors.border),
      ),
      builder: (sheetContext) => StatefulBuilder(
        builder: (context, setSheetState) => Padding(
          padding: EdgeInsets.only(
            left: 20,
            right: 20,
            top: 20,
            bottom: MediaQuery.of(context).viewInsets.bottom + 24,
          ),
          child: ListView(
            shrinkWrap: true,
            children: <Widget>[
              Row(
                children: [
                  Text(
                    'Filter laporan',
                    style: GoogleFonts.sourceSerif4(
                      fontSize: 20,
                      fontWeight: FontWeight.w600,
                      color: AppColors.ink,
                    ),
                  ),
                  const Spacer(),
                  IconButton(
                    icon: const Icon(Icons.close, color: AppColors.inkSoft),
                    onPressed: () => Navigator.of(sheetContext).pop(),
                  ),
                ],
              ),
              const SizedBox(height: 16),
              TextField(
                controller: keyword,
                decoration: const InputDecoration(labelText: 'Kata kunci'),
              ),
              const SizedBox(height: 12),
              _dropdown(
                'Kategori',
                viewModel.categories,
                category,
                (value) => setSheetState(() => category = value),
              ),
              const SizedBox(height: 12),
              _dropdown(
                'Tag Relevansi',
                viewModel.relevanceTags,
                relevanceTag,
                (value) => setSheetState(() => relevanceTag = value),
              ),
              const SizedBox(height: 12),
              _dropdown(
                'Tipe kontribusi',
                viewModel.contributionTypes,
                contributionType,
                (value) => setSheetState(() => contributionType = value),
              ),
              const SizedBox(height: 12),
              TextField(
                controller: from,
                decoration: const InputDecoration(
                  labelText: 'Dari tanggal YYYY-MM-DD',
                ),
              ),
              const SizedBox(height: 12),
              TextField(
                controller: to,
                decoration: const InputDecoration(
                  labelText: 'Sampai tanggal YYYY-MM-DD',
                ),
              ),
              const SizedBox(height: 12),
              DropdownButtonFormField<int?>(
                initialValue: minimumRating,
                decoration: const InputDecoration(labelText: 'Rating minimum'),
                items: <DropdownMenuItem<int?>>[
                  const DropdownMenuItem<int?>(
                    value: null,
                    child: Text('Semua rating'),
                  ),
                  ...List<int>.generate(10, (index) => index + 1).map(
                    (value) => DropdownMenuItem<int?>(
                      value: value,
                      child: Text('$value+'),
                    ),
                  ),
                ],
                onChanged: (value) =>
                    setSheetState(() => minimumRating = value),
              ),
              const SizedBox(height: 20),
              FilledButton(
                key: const ValueKey('library-apply-filters'),
                style: FilledButton.styleFrom(
                  backgroundColor: AppColors.copper,
                  foregroundColor: AppColors.onCopper,
                  padding: const EdgeInsets.symmetric(vertical: 14),
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(10),
                  ),
                ),
                onPressed: () => Navigator.of(sheetContext).pop(
                  LibraryFilters(
                    keyword: keyword.text,
                    category: category,
                    relevanceTag: relevanceTag,
                    contributionType: contributionType,
                    dateFromUtc: _parseDate(from.text),
                    dateToUtc: _parseDate(to.text),
                    minimumRating: minimumRating,
                  ),
                ),
                child: const Text('Terapkan'),
              ),
            ],
          ),
        ),
      ),
    );
    keyword.dispose();
    from.dispose();
    to.dispose();
    if (result != null) viewModel.setFilters(result);
  }

  Widget _dropdown(
    String label,
    List<String> values,
    String? selected,
    ValueChanged<String?> onChanged,
  ) {
    return DropdownButtonFormField<String>(
      initialValue: selected,
      decoration: InputDecoration(labelText: label),
      items: values
          .map(
            (value) =>
                DropdownMenuItem<String>(value: value, child: Text(value)),
          )
          .toList(growable: false),
      onChanged: onChanged,
    );
  }

  String _dateLabel(DateTime? value) =>
      value == null ? '' : value.toIso8601String().substring(0, 10);

  DateTime? _parseDate(String value) {
    final parsed = DateTime.tryParse(value.trim());
    return parsed == null
        ? null
        : DateTime.utc(parsed.year, parsed.month, parsed.day);
  }
}
