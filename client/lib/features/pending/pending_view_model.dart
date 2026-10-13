// Purpose: mengoordinasikan pemuatan Pending, urutan terbaru lebih dulu, dan state job laporan.
// Eksekusi penyedia/worker diwakili repositori bertipe yang disuntikkan.

import 'package:flutter/foundation.dart';

import 'pending_models.dart';

class PendingViewModel extends ChangeNotifier {
  PendingViewModel({required this.repository});

  final PendingRepository repository;
  PendingViewState state = const PendingViewState();
  bool _hasLoaded = false;

  Future<void> load({bool forceRefresh = false}) async {
    if (_hasLoaded && !forceRefresh) return;
    _hasLoaded = true;
    await refresh();
  }

  Future<void> refresh() async {
    final results = await Future.wait([
      repository.loadPending(),
      repository.loadProcessing(),
      repository.loadCompleted(),
      repository.loadFailed(),
    ]);

    final deferredResult = results[0];
    final processingResult = results[1];
    final completedResult = results[2];
    final failedResult = results[3];

    final deferred = _newestFirst(deferredResult.papers);
    final processing = _newestFirst(processingResult.papers);
    final completed = _newestFirst(completedResult.papers);
    final failed = _newestFirst(failedResult.papers);

    state = state.copyWith(
      deferredPapers: deferred,
      processingPapers: processing,
      completedPapers: completed,
      failedPapers: failed,
      syncState: deferredResult.syncState,
      message: deferredResult.message,
    );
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

  Future<void> generateReport(String paperId) async {
    if (state.generationState == ReportGenerationState.processing) return;
    if (!state.papers.any((pending) => pending.paper.id == paperId)) return;

    state = state.copyWith(
      generationState: ReportGenerationState.processing,
      activePaperId: paperId,
      message: 'Generasi report sedang diproses...',
      retryAllowed: false,
    );
    notifyListeners();

    final outcome = await repository.generateReport(paperId: paperId);
    final remaining = outcome.state == ReportGenerationState.ready
        ? state.papers
              .where((pending) => pending.paper.id != paperId)
              .toList(growable: false)
        : state.papers;
    state = state.copyWith(
      papers: remaining,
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
