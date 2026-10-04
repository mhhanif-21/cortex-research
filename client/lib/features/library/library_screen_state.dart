// Bagian state utama layar pustaka: siklus hidup, perakitan tampilan, dan label status.
part of 'library_screen.dart';

class _LibraryScreenState extends State<LibraryScreen>
    with _LibraryFilterStateMixin {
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
}
