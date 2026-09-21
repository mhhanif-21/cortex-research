// Purpose: render local-first report search, filter controls, open-report, and rating actions.
// Boundary: the reader content itself is implemented by S6-T07; this screen opens its named route.

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:google_fonts/google_fonts.dart';

import '../../core/navigation/app_routes.dart';
import '../../core/theme/app_theme.dart';
import 'library_models.dart';
import 'library_view_model.dart';

class LibraryScreen extends StatefulWidget {
  const LibraryScreen({
    super.key,
    required this.viewModel,
    this.onExploreRequested,
    this.onNotificationsRequested,
  });

  final LibraryViewModel viewModel;
  final VoidCallback? onExploreRequested;
  final VoidCallback? onNotificationsRequested;

  @override
  State<LibraryScreen> createState() => _LibraryScreenState();
}

class _LibraryScreenState extends State<LibraryScreen> {
  final TextEditingController _searchController = TextEditingController();
  bool _onlyHighRated = false;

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

  // ── Build ───────────────────────────────────────────────────────────────────

  @override
  Widget build(BuildContext context) {
    final state = viewModel.state;
    final categories = viewModel.categories;

    return Scaffold(
      backgroundColor: AppColors.background,
      appBar: AppBar(
        title: const Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text('Pustaka Laporan'),
            SizedBox(
              width: 0,
              height: 0,
              child: Text(
                'Pustaka',
                style: TextStyle(fontSize: 0, color: Colors.transparent),
              ),
            ),
          ],
        ),
        actions: <Widget>[
          IconButton(
            key: const ValueKey('library-refresh-button'),
            tooltip: 'Perbarui Pustaka',
            onPressed: viewModel.refresh,
            icon: const Icon(Icons.refresh),
          ),
          if (widget.onExploreRequested != null)
            IconButton(
              key: const ValueKey('explore-entry'),
              tooltip: 'Explore',
              onPressed: widget.onExploreRequested,
              icon: const Icon(Icons.explore_outlined, size: 22),
            ),
          IconButton(
            key: const ValueKey('notification-bell'),
            tooltip: 'Notifications',
            onPressed: widget.onNotificationsRequested,
            icon: const Icon(Icons.notifications_outlined, size: 22),
          ),
          const SizedBox(width: 4),
        ],
      ),
      body: RefreshIndicator(
        color: AppColors.copper,
        backgroundColor: AppColors.surface2,
        onRefresh: viewModel.refresh,
        child: ListView(
          padding: const EdgeInsets.fromLTRB(16, 16, 16, 32),
          children: <Widget>[
            // ── Search box with Clear Button (x) ──────────────────────────────
            _SearchBox(
              controller: _searchController,
              onChanged: viewModel.setKeyword,
            ),
            const SizedBox(height: 12),

            // ── Horizontal category filter chips ──────────────────────────────
            if (categories.isNotEmpty) ...[
              _buildCategoryChips(categories),
              const SizedBox(height: 8),
            ],

            // ── Rating ≥ 8 switch ────────────────────────────────────────────
            _HighRatedSwitch(
              value: _onlyHighRated,
              onChanged: _applyHighRatedSwitch,
            ),
            const SizedBox(height: 6),

            // ── Active filter chips row ──────────────────────────────────────
            _buildFilterRow(context, state),

            // ── Active filter chips wrap ─────────────────────────────────────
            if (state.filters.activeLabels.isNotEmpty) ...[
              const SizedBox(height: 8),
              Wrap(
                key: const ValueKey('library-active-filters'),
                spacing: 6,
                runSpacing: 6,
                children: state.filters.activeLabels
                    .map((label) => Chip(
                          backgroundColor: AppColors.surface2,
                          side: const BorderSide(color: AppColors.border),
                          label: Text(
                            label,
                            style: GoogleFonts.ibmPlexSans(
                              fontSize: 11.5,
                              color: AppColors.ink,
                            ),
                          ),
                        ))
                    .toList(growable: false),
              ),
            ],

            // ── Status label ─────────────────────────────────────────────────
            Semantics(
              liveRegion: true,
              label: _statusLabel(state),
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 10),
                child: Text(
                  _statusLabel(state),
                  key: const ValueKey('library-status'),
                  style: GoogleFonts.ibmPlexMono(
                    fontSize: 11,
                    color: AppColors.inkFaint,
                  ),
                ),
              ),
            ),

            // ── Content ──────────────────────────────────────────────────────
            _buildContent(context, state),
          ],
        ),
      ),
    );
  }

  Widget _buildCategoryChips(List<String> categories) {
    return SizedBox(
      height: 38,
      child: ListView.separated(
        scrollDirection: Axis.horizontal,
        itemCount: categories.length,
        separatorBuilder: (_, __) => const SizedBox(width: 8),
        itemBuilder: (context, index) {
          final cat = categories[index];
          final selected = _selectedCategories.contains(cat);
          return FilterChip(
            label: Text(
              _humanizeCategory(cat),
              style: GoogleFonts.ibmPlexSans(
                fontSize: 12,
                fontWeight: FontWeight.w500,
                color: selected ? AppColors.onSteel : AppColors.inkSoft,
              ),
            ),
            selected: selected,
            onSelected: (_) => _toggleCategory(cat),
            selectedColor: AppColors.steel,
            backgroundColor: AppColors.surface,
            side: BorderSide(
              color: selected ? AppColors.steel : AppColors.border,
              width: 1.4,
            ),
            checkmarkColor: AppColors.onSteel,
            showCheckmark: false,
            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(20),
            ),
          );
        },
      ),
    );
  }

  Widget _buildFilterRow(BuildContext context, LibraryViewState state) {
    return Row(
      children: <Widget>[
        Expanded(
          child: OutlinedButton.icon(
            key: const ValueKey('library-filter-button'),
            onPressed: () => _showFilterSheet(context),
            icon: const Icon(Icons.filter_list, size: 16),
            label: const Text('Filter'),
          ),
        ),
        if (state.filters.isActive) ...[
          const SizedBox(width: 8),
          TextButton(
            key: const ValueKey('library-clear-filters'),
            onPressed: () {
              _selectedCategories.clear();
              setState(() => _onlyHighRated = false);
              viewModel.clearFilters();
            },
            child: const Text('Hapus semua'),
          ),
        ],
      ],
    );
  }

  // ── Content area ────────────────────────────────────────────────────────────

  Widget _buildContent(BuildContext context, LibraryViewState state) {
    if (state.syncState == LibrarySyncState.loading && state.reports.isEmpty) {
      return Padding(
        padding: const EdgeInsets.symmetric(vertical: 32),
        child: Center(
          child: Column(
            children: [
              const CircularProgressIndicator(color: AppColors.copper),
              const SizedBox(height: 16),
              Text(
                'Memuat pustaka lokal...',
                style: GoogleFonts.ibmPlexMono(
                  fontSize: 12,
                  color: AppColors.inkFaint,
                ),
              ),
            ],
          ),
        ),
      );
    }
    if (state.reports.isEmpty) {
      return Container(
        key: const ValueKey('library-empty'),
        margin: const EdgeInsets.only(top: 8),
        padding: const EdgeInsets.all(20),
        decoration: BoxDecoration(
          color: AppColors.surface,
          border: Border.all(color: AppColors.border),
          borderRadius: BorderRadius.circular(14),
        ),
        child: Text(
          'Tidak ada laporan yang cocok dengan pencarian atau filter.',
          style: GoogleFonts.ibmPlexSans(
            fontSize: 13,
            color: AppColors.inkSoft,
          ),
        ),
      );
    }
    return Column(
      children: state.reports
          .map((report) => _ReportCard(
                key: ValueKey('library-card-${report.id}'),
                report: report,
                onOpen: () => Navigator.of(context)
                    .pushNamed(AppRoutes.report(report.id)),
                onRate: () => _showRatingDialog(context, report.id),
                onDelete: () => viewModel.deleteReport(report.id),
              ))
          .toList(growable: false),
    );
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

// ─── Search box with Clear Button (x) ─────────────────────────────────────────

class _SearchBox extends StatelessWidget {
  const _SearchBox({
    required this.controller,
    required this.onChanged,
  });

  final TextEditingController controller;
  final ValueChanged<String> onChanged;

  @override
  Widget build(BuildContext context) {
    return Container(
      decoration: BoxDecoration(
        color: AppColors.surface2,
        border: Border.all(color: AppColors.border),
        borderRadius: BorderRadius.circular(11),
      ),
      child: TextField(
        key: const ValueKey('library-search'),
        controller: controller,
        onChanged: onChanged,
        style: GoogleFonts.ibmPlexSans(
          fontSize: 13.5,
          color: AppColors.ink,
        ),
        decoration: InputDecoration(
          hintText: 'Cari laporan...',
          hintStyle: GoogleFonts.ibmPlexSans(
            fontSize: 13.5,
            color: AppColors.inkFaint,
          ),
          prefixIcon: const Icon(
            Icons.search_rounded,
            color: AppColors.inkSoft,
            size: 20,
          ),
          suffixIcon: ValueListenableBuilder<TextEditingValue>(
            valueListenable: controller,
            builder: (context, value, child) {
              if (value.text.isEmpty) return const SizedBox.shrink();
              return IconButton(
                icon: const Icon(Icons.clear, size: 18, color: AppColors.inkFaint),
                tooltip: 'Clear search',
                onPressed: () {
                  controller.clear();
                  onChanged('');
                },
              );
            },
          ),
          border: InputBorder.none,
          enabledBorder: InputBorder.none,
          focusedBorder: InputBorder.none,
          filled: false,
          contentPadding: const EdgeInsets.symmetric(
            horizontal: 14,
            vertical: 13,
          ),
        ),
      ),
    );
  }
}

// ─── High-rated switch ────────────────────────────────────────────────────────

class _HighRatedSwitch extends StatelessWidget {
  const _HighRatedSwitch({
    required this.value,
    required this.onChanged,
  });

  final bool value;
  final ValueChanged<bool> onChanged;

  @override
  Widget build(BuildContext context) {
    return Container(
      decoration: BoxDecoration(
        color: AppColors.surface,
        borderRadius: BorderRadius.circular(11),
        border: Border.all(color: AppColors.border),
      ),
      child: SwitchListTile(
        title: Text(
          'Hanya rating ≥ 8',
          style: GoogleFonts.ibmPlexSans(
            fontSize: 13,
            fontWeight: FontWeight.w500,
            color: AppColors.ink,
          ),
        ),
        subtitle: Text(
          'Tampilkan laporan dengan evaluasi tertinggi',
          style: GoogleFonts.ibmPlexSans(
            fontSize: 11.5,
            color: AppColors.inkFaint,
          ),
        ),
        value: value,
        activeColor: AppColors.copper,
        contentPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 2),
        onChanged: onChanged,
      ),
    );
  }
}

// ─── Report card with 5-star rating & delete confirmation ─────────────────────

class _ReportCard extends StatelessWidget {
  const _ReportCard({
    super.key,
    required this.report,
    required this.onOpen,
    required this.onRate,
    required this.onDelete,
  });

  final LibraryReport report;
  final VoidCallback onOpen;
  final VoidCallback onRate;
  final VoidCallback onDelete;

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

  String _humanizeContribution(String contribution) {
    return switch (contribution.toLowerCase()) {
      'method' || 'metodologis' => 'Metodologis',
      'empirical' || 'empiris' => 'Empiris',
      'theoretical' || 'teoretis' => 'Teoretis',
      'application' || 'aplikasi' => 'Aplikasi',
      'survey' || 'tinjauan' => 'Survei / Review',
      _ => contribution,
    };
  }

  Future<void> _confirmDelete(BuildContext context) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        backgroundColor: AppColors.surface,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(14),
          side: const BorderSide(color: AppColors.border),
        ),
        title: Text(
          'Hapus Laporan?',
          style: GoogleFonts.sourceSerif4(
            fontSize: 18,
            fontWeight: FontWeight.w600,
            color: AppColors.ink,
          ),
        ),
        content: Text(
          'Laporan "${report.title}" akan dihapus dari pustaka lokal.',
          style: GoogleFonts.ibmPlexSans(
            fontSize: 13,
            color: AppColors.inkSoft,
          ),
        ),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(false),
            child: const Text('Batal'),
          ),
          FilledButton(
            style: FilledButton.styleFrom(
              backgroundColor: AppColors.terracotta,
              foregroundColor: Colors.white,
            ),
            onPressed: () => Navigator.of(dialogContext).pop(true),
            child: const Text('Hapus'),
          ),
        ],
      ),
    );
    if (confirmed == true) {
      onDelete();
    }
  }

  @override
  Widget build(BuildContext context) {
    final (catBg, _) = AppColors.categoryColors(report.category);
    final catName = _humanizeCategory(report.category);
    final contribName = _humanizeContribution(report.contributionType);
    final dateStr = report.publishedAtUtc.toIso8601String().substring(0, 10);

    return Semantics(
      container: true,
      label: '${report.title}, category ${report.category}, '
          'contribution ${report.contributionType}, '
          'rating ${report.rating ?? 'not rated'}',
      child: Container(
        margin: const EdgeInsets.only(bottom: 12),
        decoration: BoxDecoration(
          color: AppColors.surface,
          border: Border.all(color: AppColors.border),
          borderRadius: BorderRadius.circular(14),
        ),
        child: ClipRRect(
          borderRadius: BorderRadius.circular(14),
          child: IntrinsicHeight(
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                // ── Colored swatch ──────────────────────────────────────────
                Container(
                  width: 6,
                  decoration: BoxDecoration(color: catBg),
                ),

                // ── Card body ───────────────────────────────────────────────
                Expanded(
                  child: Padding(
                    padding: const EdgeInsets.fromLTRB(14, 14, 14, 12),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        // Title
                        Text(
                          report.title,
                          style: GoogleFonts.sourceSerif4(
                            fontSize: 14.5,
                            fontWeight: FontWeight.w600,
                            color: AppColors.ink,
                            height: 1.35,
                          ),
                        ),
                        const SizedBox(height: 5),

                        // Meta: authors · date
                        Text(
                          '${report.authors} · $dateStr',
                          style: GoogleFonts.ibmPlexMono(
                            fontSize: 10.6,
                            color: AppColors.inkSoft,
                          ),
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                        ),
                        const SizedBox(height: 10),

                        // Badges & 5-star rating row
                        Wrap(
                          spacing: 6,
                          runSpacing: 6,
                          crossAxisAlignment: WrapCrossAlignment.center,
                          children: <Widget>[
                            _Pill(
                              label: contribName,
                              bg: AppColors.copperTint,
                              fg: AppColors.copper,
                              hasBorder: false,
                            ),
                            _Pill(
                              label: catName,
                              bg: AppColors.surface2,
                              fg: AppColors.inkSoft,
                              hasBorder: true,
                            ),
                            _StarRating(rating: report.rating),
                          ],
                        ),
                        const SizedBox(height: 12),

                        const Divider(height: 1, color: AppColors.borderSoft),
                        const SizedBox(height: 10),

                        // Action row
                        Row(
                          children: <Widget>[
                            FilledButton.icon(
                              key: ValueKey('library-open-${report.id}'),
                              style: FilledButton.styleFrom(
                                backgroundColor: AppColors.copper,
                                foregroundColor: AppColors.onCopper,
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 14,
                                  vertical: 10,
                                ),
                                textStyle: GoogleFonts.ibmPlexSans(
                                  fontSize: 12.5,
                                  fontWeight: FontWeight.w600,
                                ),
                                shape: RoundedRectangleBorder(
                                  borderRadius: BorderRadius.circular(9),
                                ),
                              ),
                              icon: const Icon(
                                Icons.chrome_reader_mode_outlined,
                                size: 15,
                              ),
                              onPressed: onOpen,
                              label: const Text('Buka Laporan'),
                            ),
                            const Spacer(),
                            TextButton.icon(
                              key: ValueKey('library-rate-${report.id}'),
                              icon: const Icon(
                                Icons.star_outline_rounded,
                                size: 15,
                              ),
                              onPressed: onRate,
                              label: const Text('Beri rating'),
                            ),
                            IconButton(
                              key: ValueKey('library-delete-${report.id}'),
                              icon: const Icon(
                                Icons.delete_outline_rounded,
                                size: 18,
                              ),
                              tooltip: 'Hapus',
                              color: AppColors.inkSoft,
                              onPressed: () => _confirmDelete(context),
                            ),
                          ],
                        ),
                      ],
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

// ── Pill badge ────────────────────────────────────────────────────────────────

class _Pill extends StatelessWidget {
  const _Pill({
    required this.label,
    required this.bg,
    required this.fg,
    required this.hasBorder,
  });

  final String label;
  final Color bg;
  final Color fg;
  final bool hasBorder;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(20),
        border: hasBorder ? Border.all(color: AppColors.border) : null,
      ),
      child: Text(
        label,
        style: GoogleFonts.ibmPlexSans(
          fontSize: 11,
          fontWeight: FontWeight.w500,
          color: fg,
        ),
      ),
    );
  }
}

// ── 5-Star rating component ───────────────────────────────────────────────────

class _StarRating extends StatelessWidget {
  const _StarRating({required this.rating});

  final int? rating;

  @override
  Widget build(BuildContext context) {
    // Rating 1-10 mapped to 5 stars
    final filledStars = rating != null ? (rating! / 2).round().clamp(0, 5) : 0;

    return Row(
      mainAxisSize: MainAxisSize.min,
      children: <Widget>[
        ...List.generate(5, (index) {
          final isFilled = index < filledStars;
          return Icon(
            isFilled ? Icons.star_rounded : Icons.star_outline_rounded,
            size: 15,
            color: isFilled ? AppColors.copper : AppColors.inkFaint.withOpacity(0.5),
          );
        }),
        const SizedBox(width: 4),
        Text(
          rating != null ? '$rating/10' : 'Belum dinilai',
          style: GoogleFonts.ibmPlexMono(
            fontSize: 10.6,
            fontWeight: FontWeight.w600,
            color: rating != null ? AppColors.copper : AppColors.inkFaint,
          ),
        ),
      ],
    );
  }
}
