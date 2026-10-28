// Purpose: mengoordinasikan pemuatan Pending, urutan terbaru lebih dulu, dan state job laporan.
// Eksekusi penyedia/worker diwakili repositori bertipe yang disuntikkan.

import 'package:flutter/foundation.dart';

import 'pending_models.dart';

class PendingViewModel extends ChangeNotifier {
  PendingViewModel({required this.repository});

  final PendingRepository repository;
  PendingViewState state = const PendingViewState();
  bool _hasLoaded = false;
  Future<void>? _refreshing;
  bool _disposed = false;

  /// Mengabaikan hasil sinkronisasi setelah scope dibuang.
  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }

  Future<void> load({bool forceRefresh = false}) async {
    if (_hasLoaded && !forceRefresh) return;
    _hasLoaded = true;
    await refresh();
  }

  /// Menggabungkan pemuatan bersamaan untuk mencegah snapshot saling menimpa.
  Future<void> refresh() =>
      _refreshing ??= _refresh().whenComplete(() => _refreshing = null);

  /// Menyinkronkan tiga daftar Activity dan status job aktif.
  Future<void> _refresh() async {
    final results = await Future.wait([
      repository.loadPending(),
      repository.loadProcessing(),
      repository.loadFailed(),
    ]);

    final deferredResult = results[0];
    final processingResult = results[1];
    final failedResult = results[2];

    final deferred = _newestFirst(deferredResult.papers);
    final processing = _newestFirst(processingResult.papers);
    final failed = _newestFirst(failedResult.papers);

    if (_disposed) return;
    state = state.copyWith(
      deferredPapers: deferred,
      processingPapers: processing,
      failedPapers: failed,
      syncState: deferredResult.syncState,
      message: deferredResult.message,
      deferredSyncState: deferredResult.syncState,
      processingSyncState: processingResult.syncState,
      failedSyncState: failedResult.syncState,
      deferredMessage: deferredResult.message,
      processingMessage: processingResult.message,
      failedMessage: failedResult.message,
      deferredCursor: deferredResult.nextCursor,
      clearDeferredCursor: deferredResult.nextCursor == null,
      processingCursor: processingResult.nextCursor,
      clearProcessingCursor: processingResult.nextCursor == null,
      failedCursor: failedResult.nextCursor,
      clearFailedCursor: failedResult.nextCursor == null,
    );
    final tracker = repository;
    final jobId = state.jobId;
    if (tracker is PendingJobTrackingRepository &&
        jobId != null &&
        state.generationState == ReportGenerationState.processing) {
      final outcome = await (tracker as PendingJobTrackingRepository)
          .loadJobStatus(jobId);
      if (_disposed) return;
      if (state.jobId == jobId && outcome != null) {
        final terminal = outcome.state != ReportGenerationState.processing;
        state = state.copyWith(
          generationState: terminal
              ? ReportGenerationState.idle
              : outcome.state,
          clearActivePaper: terminal,
          clearJobId: terminal,
          retryAllowed: false,
        );
      }
    }
    notifyListeners();
  }

  static List<PendingPaper> _newestFirst(List<PendingPaper> papers) =>
      List<PendingPaper>.from(papers)..sort(
        (left, right) => right.deferredAtUtc.compareTo(left.deferredAtUtc),
      );

  void setTab(PendingTab tab) {
    if (state.currentTab == tab) return;
    state = state.copyWith(currentTab: tab);
    notifyListeners();
  }

  /// Memuat lanjutan satu status tanpa mencampur cursor status lain.
  Future<void> loadMore(PendingTab tab) async {
    final cursor = switch (tab) {
      PendingTab.deferred => state.deferredCursor,
      PendingTab.processing => state.processingCursor,
      PendingTab.completed => state.completedCursor,
      PendingTab.failed => state.failedCursor,
    };
    if (cursor == null) return;
    final result = switch (tab) {
      PendingTab.deferred => await repository.loadPending(cursor: cursor),
      PendingTab.processing => await repository.loadProcessing(cursor: cursor),
      PendingTab.completed => await repository.loadCompleted(cursor: cursor),
      PendingTab.failed => await repository.loadFailed(cursor: cursor),
    };
    final appended = _newestFirst(<PendingPaper>[
      ..._papersFor(tab),
      ...result.papers,
    ]);
    state = switch (tab) {
      PendingTab.deferred => state.copyWith(
        deferredPapers: appended,
        deferredSyncState: result.syncState,
        deferredMessage: result.message,
        deferredCursor: result.nextCursor,
        clearDeferredCursor: result.nextCursor == null,
      ),
      PendingTab.processing => state.copyWith(
        processingPapers: appended,
        processingSyncState: result.syncState,
        processingMessage: result.message,
        processingCursor: result.nextCursor,
        clearProcessingCursor: result.nextCursor == null,
      ),
      PendingTab.completed => state.copyWith(
        completedPapers: appended,
        completedSyncState: result.syncState,
        completedMessage: result.message,
        completedCursor: result.nextCursor,
        clearCompletedCursor: result.nextCursor == null,
      ),
      PendingTab.failed => state.copyWith(
        failedPapers: appended,
        failedSyncState: result.syncState,
        failedMessage: result.message,
        failedCursor: result.nextCursor,
        clearFailedCursor: result.nextCursor == null,
      ),
    };
    notifyListeners();
  }

  /// Mengambil koleksi status yang dipilih untuk deduplikasi pagination.
  List<PendingPaper> _papersFor(PendingTab tab) => switch (tab) {
    PendingTab.deferred => state.deferredPapers,
    PendingTab.processing => state.processingPapers,
    PendingTab.completed => state.completedPapers,
    PendingTab.failed => state.failedPapers,
  };

  Future<void> generateReport(String paperId) async {
    if (state.generationState == ReportGenerationState.processing) return;
    final allPapers = <PendingPaper>[
      ...state.deferredPapers,
      ...state.processingPapers,
      ...state.completedPapers,
      ...state.failedPapers,
    ];
    if (!allPapers.any((pending) => pending.paper.id == paperId)) return;

    state = state.copyWith(
      generationState: ReportGenerationState.processing,
      activePaperId: paperId,
      message: 'Generating your report...',
      retryAllowed: false,
    );
    notifyListeners();

    final outcome = await repository.generateReport(paperId: paperId);
    final failedOutcome = outcome.state == ReportGenerationState.failed;
    List<PendingPaper> updatePapers(List<PendingPaper> papers) {
      if (outcome.state == ReportGenerationState.ready) {
        return papers
            .where((pending) => pending.paper.id != paperId)
            .toList(growable: false);
      }
      if (!failedOutcome) return papers;
      return papers
          .map(
            (pending) => pending.paper.id == paperId
                ? pending.copyWith(failureReason: outcome.message)
                : pending,
          )
          .toList(growable: false);
    }

    final deferred = updatePapers(state.deferredPapers);
    final processing = updatePapers(state.processingPapers);
    final completed = updatePapers(state.completedPapers);
    final failed = updatePapers(state.failedPapers);
    final remaining = switch (state.currentTab) {
      PendingTab.deferred => deferred,
      PendingTab.processing => processing,
      PendingTab.completed => completed,
      PendingTab.failed => failed,
    };
    state = state.copyWith(
      papers: remaining,
      deferredPapers: deferred,
      processingPapers: processing,
      completedPapers: completed,
      failedPapers: failed,
      syncState:
          remaining.isEmpty && outcome.state == ReportGenerationState.ready
          ? PendingSyncState.empty
          : state.syncState,
      generationState: outcome.state,
      message: outcome.message,
      jobId: outcome.jobId,
      clearActivePaper: outcome.state == ReportGenerationState.ready,
      retryAllowed: outcome.retryAllowed,
    );
    notifyListeners();
  }
}
