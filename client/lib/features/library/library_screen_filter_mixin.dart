// Bagian logika filter, kategori, dialog rating, dan lembar filter layar pustaka.
part of 'library_screen.dart';

mixin _LibraryFilterStateMixin on State<LibraryScreen> {
  LibraryViewModel get viewModel;

  // Filter pustaka memakai satu sumber kebenaran: viewModel.state.filters.
  bool get _onlyHighRated => viewModel.state.filters.minimumRating == 8;

  String? get _selectedCategory => viewModel.state.filters.category;

  /// Memilih satu kategori; memilih ulang kategori yang sama menghapus filter.
  void _toggleCategory(String category) {
    HapticFeedback.selectionClick();
    final current = viewModel.state.filters;
    viewModel.setFilters(
      LibraryFilters(
        keyword: current.keyword,
        category: _selectedCategory == category ? null : category,
        relevanceTag: current.relevanceTag,
        contributionType: current.contributionType,
        dateFromUtc: current.dateFromUtc,
        dateToUtc: current.dateToUtc,
        minimumRating: current.minimumRating,
      ),
    );
  }

  void _applyHighRatedSwitch(bool value) {
    HapticFeedback.selectionClick();
    final current = viewModel.state.filters;
    viewModel.setFilters(
      LibraryFilters(
        keyword: current.keyword,
        category: current.category,
        relevanceTag: current.relevanceTag,
        contributionType: current.contributionType,
        dateFromUtc: current.dateFromUtc,
        dateToUtc: current.dateToUtc,
        minimumRating: value ? 8 : null,
      ),
    );
  }

  // Humanizers

  String _humanizeCategory(String category) {
    return switch (category.toLowerCase()) {
      'machine-learning' || 'cs.lg' => 'Machine Learning',
      'computer-vision' || 'cs.cv' => 'Computer Vision',
      'nlp' || 'cs.cl' => 'NLP',
      'ai' || 'cs.ai' || 'artificial-intelligence' => 'AI',
      'information-retrieval' || 'cs.ir' => 'Information Retrieval',
      'statistical-ml' || 'stat.ml' => 'Statistical ML',
      _ =>
        category
            .replaceAll('-', ' ')
            .split(' ')
            .map(
              (w) => w.isEmpty ? '' : '${w[0].toUpperCase()}${w.substring(1)}',
            )
            .join(' '),
    };
  }

  // Rating dialog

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
          'Set a rating from 1 to 10',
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
            child: const Text('Cancel'),
          ),
          FilledButton(
            key: const ValueKey('library-rating-save'),
            onPressed: () => Navigator.of(
              dialogContext,
            ).pop(int.tryParse(controller.text.trim())),
            child: const Text('Save'),
          ),
        ],
      ),
    );
    controller.dispose();
    if (value != null) await viewModel.rateReport(reportId, value);
  }

  // Filter bottom sheet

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
                    'Filter reports',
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
                decoration: const InputDecoration(labelText: 'Keyword'),
              ),
              const SizedBox(height: 12),
              _dropdown(
                'Category',
                viewModel.categories,
                category,
                (value) => setSheetState(() => category = value),
              ),
              const SizedBox(height: 12),
              _dropdown(
                'Relevance tag',
                viewModel.relevanceTags,
                relevanceTag,
                (value) => setSheetState(() => relevanceTag = value),
              ),
              const SizedBox(height: 12),
              _dropdown(
                'Contribution type',
                viewModel.contributionTypes,
                contributionType,
                (value) => setSheetState(() => contributionType = value),
              ),
              const SizedBox(height: 12),
              TextField(
                controller: from,
                decoration: const InputDecoration(
                  labelText: 'From date YYYY-MM-DD',
                ),
              ),
              const SizedBox(height: 12),
              TextField(
                controller: to,
                decoration: const InputDecoration(
                  labelText: 'To date YYYY-MM-DD',
                ),
              ),
              const SizedBox(height: 12),
              DropdownButtonFormField<int?>(
                initialValue: minimumRating,
                decoration: const InputDecoration(labelText: 'Minimum rating'),
                items: <DropdownMenuItem<int?>>[
                  const DropdownMenuItem<int?>(
                    value: null,
                    child: Text('Any rating'),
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
                child: const Text('Apply filters'),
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
      value == null ? '' : formatDateYmd(value);

  DateTime? _parseDate(String value) => parseDateUtc(value);
}
