// Bagian state utama layar pustaka: siklus hidup, perakitan tampilan, dan aksi laporan.
part of 'library_screen.dart';

class _LibraryScreenState extends State<LibraryScreen>
    with _LibraryFilterStateMixin {
  final TextEditingController _searchController = TextEditingController();
  Timer? _searchDebounce;
  bool _openingFormats = false;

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

  @override
  Widget build(BuildContext context) {
    final state = viewModel.state;
    return Scaffold(
      appBar: PrimaryTopBar(
        title: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            const Text('Library'),
            Text(
              _countLabel(state),
              key: const ValueKey('library-count'),
              style: Theme.of(context).textTheme.labelSmall?.copyWith(
                color: context.appThemeTokens.inkSoft,
              ),
            ),
          ],
        ),
        onNotificationsRequested: widget.onNotificationsRequested,
      ),
      body: RefreshIndicator(
        onRefresh: viewModel.refresh,
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 32),
          children: <Widget>[
            if (state.syncState == LibrarySyncState.offline) ...<Widget>[
              const AppOfflineBanner(
                message: 'No connection. Showing saved reports.',
              ),
              const SizedBox(height: 12),
            ],
            AppSearchField(
              key: const ValueKey('library-search'),
              controller: _searchController,
              hint: 'Search title, author or ID',
              onChanged: _onKeywordChanged,
            ),
            const SizedBox(height: 12),
            _buildFilterRow(context, state),
            if (state.filters.activeLabels.isNotEmpty) ...<Widget>[
              const SizedBox(height: 10),
              Wrap(
                key: const ValueKey('library-active-filters'),
                spacing: 6,
                runSpacing: 6,
                children: state.filters.activeLabels
                    .map(
                      (label) => AppChip(
                        label: label,
                        tone: AppChipTone.filter,
                        selected: true,
                      ),
                    )
                    .toList(growable: false),
              ),
            ],
            Semantics(
              liveRegion: true,
              label: _statusLabel(state),
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 10),
                child: Text(
                  _statusLabel(state),
                  key: const ValueKey('library-status'),
                  style: Theme.of(context).textTheme.bodySmall,
                ),
              ),
            ),
            _buildContent(context, state),
          ],
        ),
      ),
    );
  }

  Widget _buildFilterRow(BuildContext context, LibraryViewState state) {
    return Center(
      child: SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            AppChip(
              key: const ValueKey('library-filter-button'),
              label: 'Category',
              tone: AppChipTone.filter,
              selected: state.filters.category != null,
              onTap: () => _showFilterSheet(context, 'category'),
            ),
            const SizedBox(width: 8),
            AppChip(
              key: const ValueKey('library-format-button'),
              label: 'Format',
              tone: AppChipTone.filter,
              selected: state.filters.pipelineVersion != null,
              onTap: () => _showFilterSheet(context, 'format'),
            ),
            const SizedBox(width: 8),
            AppChip(
              key: const ValueKey('library-sort-button'),
              label: state.filters.sort.label,
              tone: AppChipTone.filter,
              selected: state.filters.sort != LibrarySortOrder.newest,
              onTap: () => _showFilterSheet(context, 'sort'),
            ),
            if (state.filters.isActive) ...[
              const SizedBox(width: 8),
              AppTextLink(
                key: const ValueKey('library-clear-filters'),
                label: 'Clear all',
                onPressed: _clearAllFilters,
              ),
            ],
          ],
        ),
      ),
    );
  }

  /// Menghapus pencarian dan seluruh filter agar kolom dan hasil tetap sinkron.
  void _clearAllFilters() {
    _searchDebounce?.cancel();
    _searchController.clear();
    viewModel.clearFilters();
  }

  Widget _buildContent(BuildContext context, LibraryViewState state) {
    if (state.syncState == LibrarySyncState.loading && state.reports.isEmpty) {
      return const _LibrarySkeleton();
    }
    if (state.reports.isEmpty && state.syncState == LibrarySyncState.failure) {
      return Padding(
        padding: const EdgeInsets.only(top: 24),
        child: AppErrorState(
          key: const ValueKey('library-error'),
          message: state.message.isEmpty
              ? 'Try again when a connection is available.'
              : state.message,
          onRetry: viewModel.refresh,
        ),
      );
    }
    if (state.reports.isEmpty && state.filters.isActive) {
      return _LibraryNoResults(onClearFilters: _clearAllFilters);
    }
    if (state.reports.isEmpty) {
      return _LibraryEmpty(onExploreRequested: widget.onExploreRequested);
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        ...state.reports.map(
          (report) => _LibraryReportCard(
            key: ValueKey('library-card-${report.id}'),
            report: report,
            onOpen: () => _openFormats(report),
            onRate: () => _showRatingDialog(context, report.id),
            onMenu: () => _showReportMenu(report),
          ),
        ),
        _buildLoadMore(state),
      ],
    );
  }

  /// Meminta nilai 1-10 lalu menyimpan penilaian melalui view model.
  Future<void> _showRatingDialog(BuildContext context, String reportId) async {
    final reportIndex = viewModel.state.reports.indexWhere(
      (report) => report.id == reportId,
    );
    var selectedRating = reportIndex < 0
        ? 6
        : (viewModel.state.reports[reportIndex].rating ?? 6);
    final rating = await showDialog<int>(
      context: context,
      builder: (dialogContext) => StatefulBuilder(
        builder: (context, setDialogState) => AlertDialog(
          key: const ValueKey('library-rating-dialog'),
          title: const Text('Rate report'),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            children: <Widget>[
              Text('Your rating: $selectedRating/10'),
              Slider(
                key: const ValueKey('library-rating-slider'),
                value: selectedRating.toDouble(),
                min: 1,
                max: 10,
                divisions: 9,
                label: '$selectedRating',
                onChanged: (value) =>
                    setDialogState(() => selectedRating = value.round()),
              ),
            ],
          ),
          actions: <Widget>[
            TextButton(
              onPressed: () => Navigator.of(dialogContext).pop(),
              child: const Text('Cancel'),
            ),
            FilledButton(
              key: const ValueKey('library-rating-save'),
              onPressed: () => Navigator.of(dialogContext).pop(selectedRating),
              child: const Text('Save rating'),
            ),
          ],
        ),
      ),
    );
    if (rating != null) await viewModel.rateReport(reportId, rating);
  }

  /// Menampilkan menu aksi laporan sesuai pola LibraryMenu.
  Future<void> _showReportMenu(LibraryReport report) async {
    await showAppSheet<void>(
      context,
      title: 'Report options',
      builder: (sheetContext) => _LibraryMenuSheet(
        report: report,
        onRate: () {
          Navigator.of(sheetContext).pop();
          _showRatingDialog(context, report.id);
        },
        onGenerate: () {
          Navigator.of(sheetContext).pop();
          _openFormats(report, generateOnly: true);
        },
        onDelete: () {
          Navigator.of(sheetContext).pop();
          _confirmDelete(report);
        },
      ),
    );
  }

  /// Meminta konfirmasi hapus; batal tidak pernah memanggil repositori.
  Future<void> _confirmDelete(LibraryReport report) async {
    final confirmed = await showAppConfirmDialog(
      context,
      title: 'Delete report?',
      message:
          '"${report.title}" will be removed from your library. This cannot be undone.',
      confirmLabel: 'Delete',
      cancelLabel: 'Keep',
      destructive: true,
    );
    if (!confirmed || !mounted) return;
    await viewModel.deleteReport(report.id);
  }

  /// Membuka pemilih format tersimpan untuk paper dari kartu pustaka.
  Future<void> _openFormats(
    LibraryReport report, {
    bool generateOnly = false,
  }) async {
    if (_openingFormats) return;
    _openingFormats = true;
    try {
      final api = widget.reportFormatsApi;
      final metadataFactory = widget.reportMetadataFactory;
      if (api == null || metadataFactory == null || report.paperId.isEmpty) {
        if (generateOnly) {
          ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(
              content: Text(
                'Format generation is unavailable. Try again later.',
              ),
            ),
          );
          return;
        }
        await Navigator.of(context).pushNamed(AppRoutes.report(report.id));
        return;
      }
      final result = await api.listFormatsForPaper(
        paperId: report.paperId,
        metadata: metadataFactory(),
      );
      if (!mounted) return;
      if (!generateOnly &&
          result.isSuccess &&
          result.value?.items.length == 1) {
        await Navigator.of(
          context,
        ).pushNamed(AppRoutes.report(result.value!.items.single.reportId));
        return;
      }
      await showModalBottomSheet<void>(
        context: context,
        isScrollControlled: true,
        builder: (context) => SafeArea(
          child: ReportFormatPicker(
            paperId: report.paperId,
            generateOnly: generateOnly,
            initialResult: result,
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
    } finally {
      _openingFormats = false;
    }
  }

  Widget _buildLoadMore(LibraryViewState state) {
    if (state.reports.isEmpty) return const SizedBox.shrink();
    if (state.isLoadingMore) {
      return const Padding(
        key: ValueKey('library-loading-more'),
        padding: EdgeInsets.symmetric(vertical: 18),
        child: Center(child: CircularProgressIndicator()),
      );
    }
    if (!state.hasMore) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(top: 12),
      child: AppPrimaryButton(
        key: const ValueKey('library-load-more'),
        label: 'Load more',
        tone: AppButtonTone.secondary,
        expand: true,
        onPressed: viewModel.loadMore,
      ),
    );
  }

  String _countLabel(LibraryViewState state) {
    if (state.syncState == LibrarySyncState.loading && state.reports.isEmpty) {
      return 'Loading...';
    }
    return state.reports.length == 1
        ? '1 paper'
        : '${state.reports.length} papers';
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
