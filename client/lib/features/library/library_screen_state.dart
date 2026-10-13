// Bagian state utama layar pustaka: siklus hidup, perakitan tampilan, dan label status.
part of 'library_screen.dart';

class _LibraryScreenState extends State<LibraryScreen>
    with _LibraryFilterStateMixin {
  final TextEditingController _searchController = TextEditingController();
  Timer? _searchDebounce;

  @override
  LibraryViewModel get viewModel => widget.viewModel;

  @override
  void initState() {
    super.initState();
    viewModel.addListener(_onStateChanged);
    viewModel.load();
  }

  @override
  void dispose() {
    _searchDebounce?.cancel();
    viewModel.removeListener(_onStateChanged);
    _searchController.dispose();
    super.dispose();
  }

  /// Menunda pengiriman kata kunci agar pencarian server tidak dibanjiri tiap ketikan.
  void _onKeywordChanged(String keyword) {
    _searchDebounce?.cancel();
    _searchDebounce = Timer(
      const Duration(milliseconds: 350),
      () => viewModel.setKeyword(keyword),
    );
  }

  void _onStateChanged() {
    if (mounted) setState(() {});
  }

  // Build

  @override
  Widget build(BuildContext context) {
    final state = viewModel.state;
    final categories = viewModel.categories;

    return Scaffold(
      backgroundColor: AppColors.background,
      appBar: PrimaryTopBar(
        title: const Text('Library'),
        onExploreRequested: widget.onExploreRequested,
        onNotificationsRequested: widget.onNotificationsRequested,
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
        color: AppColors.copper,
        backgroundColor: AppColors.surface2,
        onRefresh: viewModel.refresh,
        child: ListView(
          padding: const EdgeInsets.fromLTRB(16, 16, 16, 32),
          children: <Widget>[
            // Search box with Clear Button (x)
            _SearchBox(
              controller: _searchController,
              onChanged: _onKeywordChanged,
            ),
            const SizedBox(height: 12),

            // Horizontal category filter chips
            if (categories.isNotEmpty) ...[
              _buildCategoryChips(categories),
              const SizedBox(height: 8),
            ],

            // Rating ≥ 8 switch
            _HighRatedSwitch(
              value: _onlyHighRated,
              onChanged: _applyHighRatedSwitch,
            ),
            const SizedBox(height: 6),

            // Active filter chips row
            _buildFilterRow(context, state),

            // Active filter chips wrap
            if (state.filters.activeLabels.isNotEmpty) ...[
              const SizedBox(height: 8),
              Wrap(
                key: const ValueKey('library-active-filters'),
                spacing: 6,
                runSpacing: 6,
                children: state.filters.activeLabels
                    .map(
                      (label) => Chip(
                        backgroundColor: AppColors.surface2,
                        side: const BorderSide(color: AppColors.border),
                        label: Text(
                          label,
                          style: GoogleFonts.ibmPlexSans(
                            fontSize: 11.5,
                            color: AppColors.ink,
                          ),
                        ),
                      ),
                    )
                    .toList(growable: false),
              ),
            ],

            // Status label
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

            // Content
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
          final selected = _selectedCategory == cat;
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
            onPressed: viewModel.clearFilters,
            child: const Text('Clear all'),
          ),
        ],
      ],
    );
  }

  // Content area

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
                'Loading library...',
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
    if (state.reports.isEmpty && state.syncState == LibrarySyncState.failure) {
      return SizedBox(
        height: 260,
        child: StatusView(
          key: const ValueKey('library-error'),
          label: 'Library could not be loaded',
          message: state.message.isEmpty
              ? 'Try again when a connection is available.'
              : state.message,
          icon: Icons.cloud_off_outlined,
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
          'No reports match the current search or filters.',
          style: GoogleFonts.ibmPlexSans(
            fontSize: 13,
            color: AppColors.inkSoft,
          ),
        ),
      );
    }
    return Column(
      children: <Widget>[
        ...state.reports.map(
          (report) => _ReportCard(
            key: ValueKey('library-card-${report.id}'),
            report: report,
            onOpen: () => _openFormats(report),
            onGenerate: () => _openFormats(report),
            onRate: () => _showRatingDialog(context, report.id),
            onDelete: () => viewModel.deleteReport(report.id),
          ),
        ),
        _buildLoadMore(state),
      ],
    );
  }

  /// Membuka pemilih format tersimpan untuk paper dari kartu pustaka.
  Future<void> _openFormats(LibraryReport report) async {
    final api = widget.reportFormatsApi;
    final metadataFactory = widget.reportMetadataFactory;
    if (api == null || metadataFactory == null || report.paperId.isEmpty) {
      await Navigator.of(context).pushNamed(AppRoutes.report(report.id));
      return;
    }
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      builder: (context) => SafeArea(
        child: ReportFormatPicker(
          paperId: report.paperId,
          api: api,
          metadataFactory: metadataFactory,
          onOpenReport: (format) {
            Navigator.of(
              this.context,
            ).pushNamed(AppRoutes.report(format.reportId));
          },
          onGenerateFormat: (version) =>
              widget.onGenerateFormatRequested?.call(report.paperId, version),
        ),
      ),
    );
  }

  Widget _buildLoadMore(LibraryViewState state) {
    if (state.reports.isEmpty) return const SizedBox.shrink();
    if (state.isLoadingMore) {
      return const Padding(
        key: ValueKey('library-loading-more'),
        padding: EdgeInsets.symmetric(vertical: 18),
        child: Center(
          child: CircularProgressIndicator(color: AppColors.copper),
        ),
      );
    }
    if (!state.hasMore) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(top: 12),
      child: OutlinedButton(
        key: const ValueKey('library-load-more'),
        onPressed: viewModel.loadMore,
        child: const Text('Load more'),
      ),
    );
  }

  String _statusLabel(LibraryViewState state) {
    switch (state.syncState) {
      case LibrarySyncState.loading:
        return 'Loading library';
      case LibrarySyncState.stale:
        return 'Showing ${state.reports.length} local reports; refresh in progress.';
      case LibrarySyncState.synced:
        return state.hasMore
            ? '${state.reports.length} results loaded; another page is available.'
            : '${state.reports.length} results found.';
      case LibrarySyncState.offline:
        return 'Offline - showing ${state.reports.length} local results.';
      case LibrarySyncState.failure:
        return 'Library could not be loaded: ${state.message}';
      case LibrarySyncState.empty:
        return 'No saved reports.';
    }
  }
}
