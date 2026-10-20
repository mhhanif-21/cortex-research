// Purpose: menyusun konten tiap tab Activity dari state server yang tersedia.
// Mixin menjaga state tab tetap pada layar sambil memisahkan perakitan section.
part of 'pending_screen.dart';

mixin _PendingScreenSections on State<PendingScreen> {
  /// Menyediakan view model utama tanpa menyalin state bisnis.
  PendingViewModel get viewModel;

  /// Menyediakan label tab untuk kartu dan tombol pagination.
  String _tabLabel(PendingTab tab);

  /// Menyediakan pembuka detail kegagalan dari state layar.
  void _openFailedDetail(PendingPaper pending);

  /// Menyediakan formatter timestamp untuk kartu aktivitas.
  String _formatTimestamp(DateTime time);

  /// Menyediakan formatter jam untuk status antrean.
  String _formatTimeOnly(DateTime time);

  /// Menghitung jumlah item per tab untuk lencana pada tab bar.
  Map<PendingTab, int> _tabCounts(PendingViewState state) => <PendingTab, int>{
    PendingTab.processing: state.processingPapers.length,
    PendingTab.deferred: state.deferredPapers.length,
    PendingTab.completed: state.completedPapers.length,
    PendingTab.failed: state.failedPapers.length,
  };

  /// Menentukan apakah seluruh tab kosong tanpa pemuatan atau kegagalan aktif.
  bool _isCompletelyEmpty(PendingViewState state) {
    final allEmpty =
        state.processingPapers.isEmpty &&
        state.deferredPapers.isEmpty &&
        state.completedPapers.isEmpty &&
        state.failedPapers.isEmpty;
    if (!allEmpty) return false;
    return state.processingSyncState == PendingSyncState.empty &&
        state.deferredSyncState == PendingSyncState.empty &&
        state.completedSyncState == PendingSyncState.empty &&
        state.failedSyncState == PendingSyncState.empty;
  }

  /// Mengambil koleksi paper untuk tab yang dipilih.
  List<PendingPaper> _papersFor(PendingViewState state, PendingTab tab) =>
      switch (tab) {
        PendingTab.processing => state.processingPapers,
        PendingTab.deferred => state.deferredPapers,
        PendingTab.completed => state.completedPapers,
        PendingTab.failed => state.failedPapers,
      };

  /// Mengambil status sinkronisasi untuk tab yang dipilih.
  PendingSyncState _statusFor(PendingViewState state, PendingTab tab) =>
      switch (tab) {
        PendingTab.processing => state.processingSyncState,
        PendingTab.deferred => state.deferredSyncState,
        PendingTab.completed => state.completedSyncState,
        PendingTab.failed => state.failedSyncState,
      };

  /// Mengambil pesan sinkronisasi untuk tab yang dipilih.
  String _messageFor(PendingViewState state, PendingTab tab) => switch (tab) {
    PendingTab.processing => state.processingMessage,
    PendingTab.deferred => state.deferredMessage,
    PendingTab.completed => state.completedMessage,
    PendingTab.failed => state.failedMessage,
  };

  /// Mengambil cursor halaman lanjutan untuk tab yang dipilih.
  String? _cursorFor(PendingViewState state, PendingTab tab) => switch (tab) {
    PendingTab.processing => state.processingCursor,
    PendingTab.deferred => state.deferredCursor,
    PendingTab.completed => state.completedCursor,
    PendingTab.failed => state.failedCursor,
  };

  /// Merender konten tab terpilih termasuk state loading, error, offline, dan kosong.
  Widget _buildTabContent(
    BuildContext context,
    PendingViewState state,
    PendingTab tab,
  ) {
    final papers = _papersFor(state, tab);
    final status = _statusFor(state, tab);
    final message = _messageFor(state, tab);
    final loading = status == PendingSyncState.loading && papers.isEmpty;

    if (loading) return const AppSkeletonList(rows: 3);
    if (status == PendingSyncState.failure && papers.isEmpty) {
      return AppErrorState(
        key: ValueKey('activity-error-${tab.name}'),
        title: '${_tabLabel(tab)} could not be loaded',
        message: message.isEmpty
            ? 'Try again when a connection is available.'
            : message,
        onRetry: viewModel.refresh,
      );
    }
    if (papers.isEmpty) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          if (status == PendingSyncState.offline)
            AppOfflineBanner(message: _offlineMessage(message)),
          _ActivityTabEmpty(
            key: ValueKey('activity-empty-${tab.name}'),
            tab: tab,
            message: _emptyMessage(tab),
          ),
        ],
      );
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        if (status == PendingSyncState.offline ||
            status == PendingSyncState.failure)
          Padding(
            padding: const EdgeInsets.only(bottom: 10),
            child: AppStatusBanner(
              key: ValueKey('activity-warning-${tab.name}'),
              tone: status == PendingSyncState.failure
                  ? AppStatusTone.error
                  : AppStatusTone.info,
              message: message.isEmpty
                  ? 'Showing the saved activity on this phone.'
                  : message,
            ),
          ),
        ...papers.map(
          (pending) => _ActivityPaperCard(
            pending: pending,
            tab: tab,
            isProcessing: _isProcessing(state, pending),
            isRetry: _isRetry(state, pending),
            formatTimeOnly: _formatTimeOnly,
            formatTimestamp: _formatTimestamp,
            onOpenPaper: () => Navigator.of(
              context,
            ).pushNamed(AppRoutes.triage(pending.paper.id)),
            onGenerate: () => viewModel.generateReport(pending.paper.id),
            onViewProgress: () => _viewProgress(context, pending),
            onOpenReport: () => _openReport(context, pending),
            onShowFailure: () => _openFailedDetail(pending),
          ),
        ),
        if (_cursorFor(state, tab) != null)
          Align(
            alignment: Alignment.center,
            child: TextButton(
              key: ValueKey('activity-load-more-${tab.name}'),
              onPressed: () => viewModel.loadMore(tab),
              child: Text('Load more ${_tabLabel(tab).toLowerCase()}'),
            ),
          ),
      ],
    );
  }

  bool _isProcessing(PendingViewState state, PendingPaper pending) =>
      state.activePaperId == pending.paper.id &&
      state.generationState == ReportGenerationState.processing;

  bool _isRetry(PendingViewState state, PendingPaper pending) =>
      state.activePaperId == pending.paper.id &&
      (state.generationState == ReportGenerationState.failed ||
          state.generationState == ReportGenerationState.quota) &&
      state.retryAllowed;

  void _viewProgress(BuildContext context, PendingPaper pending) {
    final jobId = pending.jobId;
    if (widget.onReportGenerationRequested != null && jobId != null) {
      widget.onReportGenerationRequested!(pending.paper.id, jobId);
      return;
    }
    Navigator.of(
      context,
    ).pushNamed(AppRoutes.reportGenerate(pending.paper.id), arguments: jobId);
  }

  void _openReport(BuildContext context, PendingPaper pending) {
    final reportId = pending.reportId;
    if (reportId != null && reportId.isNotEmpty) {
      Navigator.of(context).pushNamed(AppRoutes.report(reportId));
      return;
    }
    Navigator.of(context).pushNamed(
      AppRoutes.reportGenerate(pending.paper.id),
      arguments: pending.jobId,
    );
  }

  String _emptyMessage(PendingTab tab) => switch (tab) {
    PendingTab.processing => 'No reports are processing right now.',
    PendingTab.deferred => 'No papers are waiting for a decision.',
    PendingTab.completed => 'Completed reports will appear here.',
    PendingTab.failed => 'No reports have failed.',
  };

  String _offlineMessage(String message) => message.isEmpty
      ? 'You are offline. Showing the activity saved on this phone.'
      : message;

  String _jobTitle(ReportGenerationState state) => switch (state) {
    ReportGenerationState.idle => 'No active job',
    ReportGenerationState.processing => 'Generating report',
    ReportGenerationState.ready => 'Report ready',
    ReportGenerationState.quota => 'Quota unavailable',
    ReportGenerationState.failed => 'Report generation failed',
  };

  IconData _jobIcon(ReportGenerationState state) => switch (state) {
    ReportGenerationState.processing => Icons.hourglass_top,
    ReportGenerationState.ready => Icons.check_circle_outline,
    ReportGenerationState.quota => Icons.schedule,
    ReportGenerationState.failed => Icons.error_outline,
    ReportGenerationState.idle => Icons.info_outline,
  };
}
