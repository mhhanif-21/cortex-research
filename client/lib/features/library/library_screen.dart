// Purpose: render local-first report search, filter controls, open-report, and rating actions.
// Boundary: the reader content itself is implemented by S6-T07; this screen opens its named route.

import 'package:flutter/material.dart';

import '../../core/navigation/app_routes.dart';
import 'library_models.dart';
import 'library_view_model.dart';

class LibraryScreen extends StatefulWidget {
  const LibraryScreen({super.key, required this.viewModel});

  final LibraryViewModel viewModel;

  @override
  State<LibraryScreen> createState() => _LibraryScreenState();
}

class _LibraryScreenState extends State<LibraryScreen> {
  final TextEditingController _searchController = TextEditingController();

  LibraryViewModel get viewModel => widget.viewModel;

  @override
  void initState() {
    super.initState();
    viewModel.addListener(_onStateChanged);
    viewModel.load();
  }

  @override
  void dispose() {
    viewModel.removeListener(_onStateChanged);
    _searchController.dispose();
    super.dispose();
  }

  void _onStateChanged() {
    if (mounted) setState(() {});
  }

  @override
  Widget build(BuildContext context) {
    final state = viewModel.state;
    return Scaffold(
      appBar: AppBar(
        title: const Text('Report Library'),
        actions: <Widget>[
          IconButton(
            key: const ValueKey('library-refresh-button'),
            tooltip: 'Refresh library',
            onPressed: viewModel.refresh,
            icon: const Icon(Icons.refresh),
          ),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: viewModel.refresh,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: <Widget>[
            TextField(
              key: const ValueKey('library-search'),
              controller: _searchController,
              onChanged: viewModel.setKeyword,
              decoration: const InputDecoration(
                labelText: 'Cari report',
                prefixIcon: Icon(Icons.search),
              ),
            ),
            const SizedBox(height: 8),
            Row(
              children: <Widget>[
                Expanded(
                  child: OutlinedButton.icon(
                    key: const ValueKey('library-filter-button'),
                    onPressed: () => _showFilterSheet(context),
                    icon: const Icon(Icons.filter_list),
                    label: const Text('Filter'),
                  ),
                ),
                if (state.filters.isActive) ...[
                  const SizedBox(width: 8),
                  TextButton(
                    key: const ValueKey('library-clear-filters'),
                    onPressed: viewModel.clearFilters,
                    child: const Text('Hapus semua'),
                  ),
                ],
              ],
            ),
            if (state.filters.activeLabels.isNotEmpty)
              Wrap(
                key: const ValueKey('library-active-filters'),
                spacing: 6,
                children: state.filters.activeLabels
                    .map((label) => Chip(label: Text(label)))
                    .toList(growable: false),
              ),
            Semantics(
              liveRegion: true,
              label: _statusLabel(state),
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 12),
                child: Text(
                  _statusLabel(state),
                  key: const ValueKey('library-status'),
                ),
              ),
            ),
            _buildContent(context, state),
          ],
        ),
      ),
    );
  }

  Widget _buildContent(BuildContext context, LibraryViewState state) {
    if (state.syncState == LibrarySyncState.loading && state.reports.isEmpty) {
      return const Text('Memuat library lokal...');
    }
    if (state.reports.isEmpty) {
      return const Card(
        key: ValueKey('library-empty'),
        child: Padding(
          padding: EdgeInsets.all(20),
          child: Text(
            'Tidak ada report yang cocok dengan pencarian atau filter.',
          ),
        ),
      );
    }
    return Column(
      children: state.reports
          .map((report) => _buildReportCard(context, report))
          .toList(growable: false),
    );
  }

  Widget _buildReportCard(BuildContext context, LibraryReport report) {
    return Semantics(
      key: ValueKey('library-semantic-${report.id}'),
      container: true,
      label:
          '${report.title}, kategori ${report.category}, kontribusi ${report.contributionType}, '
          'rating ${report.rating ?? 'belum ada'}',
      child: Card(
        key: ValueKey('library-card-${report.id}'),
        margin: const EdgeInsets.only(bottom: 12),
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text(
                report.title,
                style: const TextStyle(fontWeight: FontWeight.bold),
              ),
              const SizedBox(height: 4),
              Text(report.authors),
              Text('Kategori: ${report.category}'),
              Text('Kontribusi: ${report.contributionType}'),
              Text('Rating: ${report.rating ?? '-'} / 10'),
              const SizedBox(height: 8),
              Wrap(
                spacing: 8,
                children: <Widget>[
                  OutlinedButton(
                    key: ValueKey('library-open-${report.id}'),
                    onPressed: () => Navigator.of(
                      context,
                    ).pushNamed(AppRoutes.report(report.id)),
                    child: const Text('Buka report'),
                  ),
                  TextButton(
                    key: ValueKey('library-rate-${report.id}'),
                    onPressed: () => _showRatingDialog(context, report.id),
                    child: const Text('Beri rating'),
                  ),
                  TextButton(
                    key: ValueKey('library-delete-${report.id}'),
                    onPressed: () => viewModel.deleteReport(report.id),
                    child: const Text('Hapus'),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }

  Future<void> _showRatingDialog(BuildContext context, String reportId) async {
    final controller = TextEditingController();
    final value = await showDialog<int>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('Beri rating 1-10'),
        content: TextField(
          key: const ValueKey('library-rating-input'),
          controller: controller,
          keyboardType: TextInputType.number,
          decoration: const InputDecoration(labelText: 'Rating'),
        ),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(),
            child: const Text('Batal'),
          ),
          FilledButton(
            key: const ValueKey('library-rating-save'),
            onPressed: () => Navigator.of(
              dialogContext,
            ).pop(int.tryParse(controller.text.trim())),
            child: const Text('Simpan'),
          ),
        ],
      ),
    );
    controller.dispose();
    if (value != null) await viewModel.rateReport(reportId, value);
  }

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
      builder: (sheetContext) => StatefulBuilder(
        builder: (context, setSheetState) => Padding(
          padding: EdgeInsets.only(
            left: 16,
            right: 16,
            top: 16,
            bottom: MediaQuery.of(context).viewInsets.bottom + 16,
          ),
          child: ListView(
            shrinkWrap: true,
            children: <Widget>[
              const Text(
                'Filter report',
                style: TextStyle(fontSize: 20, fontWeight: FontWeight.bold),
              ),
              TextField(
                controller: keyword,
                decoration: const InputDecoration(labelText: 'Kata kunci'),
              ),
              _dropdown(
                'Kategori',
                viewModel.categories,
                category,
                (value) => setSheetState(() => category = value),
              ),
              _dropdown(
                'Relevance tag',
                viewModel.relevanceTags,
                relevanceTag,
                (value) => setSheetState(() => relevanceTag = value),
              ),
              _dropdown(
                'Tipe kontribusi',
                viewModel.contributionTypes,
                contributionType,
                (value) => setSheetState(() => contributionType = value),
              ),
              TextField(
                controller: from,
                decoration: const InputDecoration(
                  labelText: 'Dari tanggal YYYY-MM-DD',
                ),
              ),
              TextField(
                controller: to,
                decoration: const InputDecoration(
                  labelText: 'Sampai tanggal YYYY-MM-DD',
                ),
              ),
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
              const SizedBox(height: 12),
              FilledButton(
                key: const ValueKey('library-apply-filters'),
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

  String _statusLabel(LibraryViewState state) {
    switch (state.syncState) {
      case LibrarySyncState.loading:
        return 'Memuat library';
      case LibrarySyncState.stale:
        return '${state.reports.length} report lokal ditampilkan; refresh berjalan.';
      case LibrarySyncState.synced:
        return '${state.reports.length} hasil ditemukan.';
      case LibrarySyncState.offline:
        return 'Offline - ${state.reports.length} hasil lokal ditampilkan.';
      case LibrarySyncState.failure:
        return 'Library gagal dimuat: ${state.message}';
      case LibrarySyncState.empty:
        return 'Tidak ada report tersimpan.';
    }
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
