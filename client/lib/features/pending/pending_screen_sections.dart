// Purpose: membangun bagian aktivitas dan status sinkronisasi pada layar Pending.
// Mixin mempertahankan sumber state di layar sambil memisahkan perakitan section.
part of 'pending_screen.dart';

mixin _PendingScreenSections on State<PendingScreen> {
  /// Menyediakan state section yang dikelola oleh state layar.
  Set<String> get _expandedSections;

  /// Menyediakan view model utama tanpa menyalin state bisnis.
  PendingViewModel get viewModel;

  /// Menyediakan label tab untuk kartu dan tombol pagination.
  String _tabLabel(PendingTab tab);

  /// Menyediakan pembangun kartu yang tetap berada pada state layar.
  Widget _buildPaperCard(
    BuildContext context,
    PendingViewState state,
    PendingPaper paper,
    PendingTab tab,
  );

  /// Merakit section aktivitas dari state server dan cache yang tersedia.
  Widget _buildContent(BuildContext context, PendingViewState state) {
    return Column(
      children: <Widget>[
        _buildSection(
          context,
          state,
          keyName: 'in-progress',
          title: 'In progress',
          papers: state.processingPapers,
          status: state.processingSyncState,
          message: state.processingMessage,
          tab: PendingTab.processing,
          emptyMessage: 'No reports are processing right now.',
          paginationTabs: const <PendingTab>[PendingTab.processing],
        ),
        _buildSection(
          context,
          state,
          keyName: 'needs-attention',
          title: 'Needs attention',
          papers: <PendingPaper>[...state.deferredPapers, ...state.failedPapers]
            ..sort(
              (left, right) =>
                  right.deferredAtUtc.compareTo(left.deferredAtUtc),
            ),
          status: _combinedStatus(
            state.deferredSyncState,
            state.failedSyncState,
          ),
          message: <String>[
            state.deferredMessage,
            state.failedMessage,
          ].where((value) => value.isNotEmpty).join(' '),
          tab: PendingTab.deferred,
          emptyMessage: 'No papers need attention right now.',
          failedIds: state.failedPapers.map((paper) => paper.paper.id).toSet(),
          paginationTabs: const <PendingTab>[
            PendingTab.deferred,
            PendingTab.failed,
          ],
        ),
        _buildSection(
          context,
          state,
          keyName: 'completed',
          title: 'Completed',
          papers: state.completedPapers,
          status: state.completedSyncState,
          message: state.completedMessage,
          tab: PendingTab.completed,
          emptyMessage: 'Completed reports will appear here.',
          paginationTabs: const <PendingTab>[PendingTab.completed],
        ),
      ],
    );
  }

  /// Menggabungkan status deferred dan failed dengan urutan prioritas eksplisit.
  PendingSyncState _combinedStatus(
    PendingSyncState first,
    PendingSyncState second,
  ) {
    if (first == PendingSyncState.failure ||
        second == PendingSyncState.failure) {
      return PendingSyncState.failure;
    }
    if (first == PendingSyncState.loading ||
        second == PendingSyncState.loading) {
      return PendingSyncState.loading;
    }
    if (first == PendingSyncState.offline ||
        second == PendingSyncState.offline) {
      return PendingSyncState.offline;
    }
    return PendingSyncState.ready;
  }

  /// Merender satu section, pesan status, kartu, dan pagination tab terkait.
  Widget _buildSection(
    BuildContext context,
    PendingViewState state, {
    required String keyName,
    required String title,
    required List<PendingPaper> papers,
    required PendingSyncState status,
    required String message,
    required PendingTab tab,
    required String emptyMessage,
    Set<String> failedIds = const <String>{},
    required List<PendingTab> paginationTabs,
  }) {
    final expanded = _expandedSections.contains(keyName);
    final isLoading = status == PendingSyncState.loading && papers.isEmpty;
    final hasError = status == PendingSyncState.failure;
    final tokens = _themeTokens(context);
    return Card(
      key: ValueKey('activity-section-$keyName'),
      margin: const EdgeInsets.only(bottom: 12),
      color: tokens.surface,
      child: Column(
        children: <Widget>[
          ListTile(
            title: Text(title, style: Theme.of(context).textTheme.titleMedium),
            subtitle: Text('${papers.length} items'),
            trailing: Icon(expanded ? Icons.expand_less : Icons.expand_more),
            onTap: () => setState(() {
              if (expanded) {
                _expandedSections.remove(keyName);
              } else {
                _expandedSections.add(keyName);
              }
            }),
          ),
          if (expanded)
            Padding(
              padding: const EdgeInsets.fromLTRB(12, 0, 12, 12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: <Widget>[
                  if (isLoading)
                    const _EmptySlate(message: 'Loading activity…')
                  else if (hasError && papers.isEmpty)
                    StatusView(
                      key: ValueKey('activity-error-$keyName'),
                      label: '$title could not be loaded',
                      message: message.isEmpty
                          ? 'Try again when a connection is available.'
                          : message,
                      icon: Icons.cloud_off_outlined,
                    )
                  else if (papers.isEmpty)
                    _EmptySlate(
                      key: ValueKey('activity-empty-$keyName'),
                      message: emptyMessage,
                    )
                  else ...<Widget>[
                    if (hasError || status == PendingSyncState.offline)
                      StatusView(
                        key: ValueKey('activity-warning-$keyName'),
                        label: hasError
                            ? 'Some activity unavailable'
                            : 'Offline activity',
                        message: message.isEmpty
                            ? 'Showing the available saved activity.'
                            : message,
                        icon: Icons.cloud_off_outlined,
                      ),
                    ...papers.map(
                      (paper) => _buildPaperCard(
                        context,
                        state,
                        paper,
                        failedIds.contains(paper.paper.id)
                            ? PendingTab.failed
                            : tab,
                      ),
                    ),
                  ],
                  ...paginationTabs
                      .where((item) => _cursorFor(state, item) != null)
                      .map(
                        (item) => Align(
                          alignment: Alignment.center,
                          child: TextButton(
                            key: ValueKey('activity-load-more-${item.name}'),
                            onPressed: () => viewModel.loadMore(item),
                            child: Text(
                              'Load more ${_tabLabel(item).toLowerCase()}',
                            ),
                          ),
                        ),
                      ),
                ],
              ),
            ),
        ],
      ),
    );
  }

  /// Mengambil cursor untuk halaman lanjutan pada setiap tab aktivitas.
  String? _cursorFor(PendingViewState state, PendingTab tab) => switch (tab) {
    PendingTab.deferred => state.deferredCursor,
    PendingTab.processing => state.processingCursor,
    PendingTab.completed => state.completedCursor,
    PendingTab.failed => state.failedCursor,
  };
}
