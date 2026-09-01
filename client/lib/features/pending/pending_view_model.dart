// Purpose: orchestrate Pending loading, newest-first ordering, and report job state.
// Boundary: provider/worker execution is represented by the injected typed repository.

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
    final result = await repository.loadPending();
    final papers = List<PendingPaper>.from(
      result.papers,
    )..sort((left, right) => right.deferredAtUtc.compareTo(left.deferredAtUtc));
    state = state.copyWith(
      papers: papers,
      syncState: result.syncState,
      message: result.message,
    );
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
