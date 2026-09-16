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
        title: const Text('Pustaka Laporan'),
        actions: <Widget>[
          IconButton(
            key: const ValueKey('library-refresh-button'),
            tooltip: 'Perbarui Pustaka',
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
                labelText: 'Cari laporan',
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
      return const Text('Memuat pustaka lokal...');
    }
    if (state.reports.isEmpty) {
      return const Card(
        key: ValueKey('library-empty'),
        child: Padding(
          padding: EdgeInsets.all(20),
          child: Text(
            'Tidak ada laporan yang cocok dengan pencarian atau filter.',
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

  String _humanizeCategory(String category) {
    return switch (category.toLowerCase()) {
      'machine-learning' || 'cs.lg' => 'Machine Learning',
      'computer-vision' || 'cs.cv' => 'Computer Vision',
      'nlp' || 'cs.cl' => 'Natural Language Processing',
      'ai' || 'cs.ai' => 'Artificial Intelligence',
      'information-retrieval' || 'cs.ir' => 'Information Retrieval',
      'statistical-ml' || 'stat.ml' => 'Statistical ML',
      _ => category.replaceAll('-', ' ').split(' ').map((w) => w.isEmpty ? '' : '${w[0].toUpperCase()}${w.substring(1)}').join(' '),
    };
  }

  String _humanizeContribution(String contribution) {
    return switch (contribution.toLowerCase()) {
      'methodological' || 'method' => 'Metodologis',
      'empirical' => 'Empiris',
      'theoretical' || 'theory' => 'Teoretis',
      'application' || 'applied' => 'Aplikasi',
      'survey' || 'review' => 'Tinjauan / Survei',
      _ => contribution,
    };
  }

  Widget _buildReportCard(BuildContext context, LibraryReport report) {
    final catName = _humanizeCategory(report.category);
    final contribName = _humanizeContribution(report.contributionType);
    return Semantics(
      key: ValueKey('library-semantic-${report.id}'),
      container: true,
      label:
          '${report.title}, kategori ${report.category}, kontribusi ${report.contributionType}, '
          'rating ${report.rating ?? 'belum ada'}',
      child: Card(
        key: ValueKey('library-card-${report.id}'),
        margin: const EdgeInsets.only(bottom: 14),
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text(
                report.title,
                style: const TextStyle(
                  fontWeight: FontWeight.w700,
                  fontSize: 16,
                  height: 1.3,
                ),
              ),
              const SizedBox(height: 6),
              Row(
                children: [
                  Icon(Icons.person_outline, size: 14, color: Colors.grey.shade600),
                  const SizedBox(width: 6),
                  Expanded(
                    child: Text(
                      report.authors,
                      style: TextStyle(fontSize: 13, color: Colors.grey.shade700),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 10),
              Wrap(
                spacing: 8,
                runSpacing: 6,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: [
                  Container(
                    padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                    decoration: BoxDecoration(
                      color: Theme.of(context).colorScheme.primaryContainer.withAlpha(40),
                      borderRadius: BorderRadius.circular(6),
                      border: Border.all(color: Theme.of(context).colorScheme.primary.withAlpha(50)),
                    ),
                    child: Text(
                      catName,
                      style: TextStyle(
                        fontSize: 12,
                        fontWeight: FontWeight.w600,
                        color: Theme.of(context).colorScheme.primary,
                      ),
                    ),
                  ),
                  Container(
                    padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                    decoration: BoxDecoration(
                      color: Theme.of(context).colorScheme.surfaceContainerHighest.withAlpha(90),
                      borderRadius: BorderRadius.circular(6),
                    ),
                    child: Text(
                      contribName,
                      style: TextStyle(
                        fontSize: 12,
                        color: Colors.grey.shade800,
                      ),
                    ),
                  ),
                  Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Icon(
                        report.rating != null ? Icons.star_rounded : Icons.star_outline_rounded,
                        size: 16,
                        color: report.rating != null ? Colors.amber.shade700 : Colors.grey.shade400,
                      ),
                      const SizedBox(width: 4),
                      Text(
                        report.rating != null ? '${report.rating}/10' : 'Belum dinilai',
                        style: TextStyle(
                          fontSize: 12,
                          fontWeight: FontWeight.w600,
                          color: report.rating != null ? Colors.amber.shade900 : Colors.grey.shade600,
                        ),
                      ),
                    ],
                  ),
                ],
              ),
              const SizedBox(height: 14),
              const Divider(height: 1),
              const SizedBox(height: 10),
              Row(
                children: <Widget>[
                  FilledButton.tonalIcon(
                    key: ValueKey('library-open-${report.id}'),
                    icon: const Icon(Icons.chrome_reader_mode_outlined, size: 16),
                    onPressed: () => Navigator.of(
                      context,
                    ).pushNamed(AppRoutes.report(report.id)),
                    label: const Text('Buka Laporan'),
                  ),
                  const Spacer(),
                  TextButton.icon(
                    key: ValueKey('library-rate-${report.id}'),
                    icon: const Icon(Icons.star_outline, size: 16),
                    onPressed: () => _showRatingDialog(context, report.id),
                    label: const Text('Beri rating'),
                  ),
                  IconButton(
                    key: ValueKey('library-delete-${report.id}'),
                    icon: const Icon(Icons.delete_outline, size: 18),
                    tooltip: 'Hapus',
                    onPressed: () => viewModel.deleteReport(report.id),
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
                'Filter laporan',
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
                'Tag Relevansi',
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
        return 'Memuat pustaka';
      case LibrarySyncState.stale:
        return '${state.reports.length} laporan lokal ditampilkan; refresh berjalan.';
      case LibrarySyncState.synced:
        return '${state.reports.length} hasil ditemukan.';
      case LibrarySyncState.offline:
        return 'Luring - ${state.reports.length} hasil lokal ditampilkan.';
      case LibrarySyncState.failure:
        return 'Pustaka gagal dimuat: ${state.message}';
      case LibrarySyncState.empty:
        return 'Tidak ada laporan tersimpan.';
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
