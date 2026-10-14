// Purpose: mendefinisikan kontrak layar Pending, job lokal, dan repositori fake bertipe.
// MVP ini memodelkan state klien deterministik; eksekusi worker laporan berada di luar lingkup.

import '../today/today_models.dart';

class PendingPaper {
  const PendingPaper({
    required this.paper,
    required this.deferredAtUtc,
    this.jobId,
    this.reportId,
    this.nextAttemptAt,
    this.reportFailed = false,
  });

  final DailyPaper paper;
  final DateTime deferredAtUtc;
  final String? jobId;
  final String? reportId;
  final DateTime? nextAttemptAt;
  final bool reportFailed;
}

enum PendingSyncState { loading, ready, offline, failure, empty }

enum ReportGenerationState { idle, processing, ready, quota, failed }

class PendingLoadResult {
  const PendingLoadResult._({
    required this.papers,
    required this.syncState,
    this.message = '',
    this.nextCursor,
  });

  final List<PendingPaper> papers;
  final PendingSyncState syncState;
  final String message;
  final String? nextCursor;

  factory PendingLoadResult.success(
    List<PendingPaper> papers, {
    String? nextCursor,
  }) {
    return PendingLoadResult._(
      papers: List<PendingPaper>.unmodifiable(papers),
      nextCursor: nextCursor,
      syncState: papers.isEmpty
          ? PendingSyncState.empty
          : PendingSyncState.ready,
    );
  }

  factory PendingLoadResult.offline({
    required List<PendingPaper> papers,
    String message = 'Offline - menampilkan paper tertunda dari lokal.',
    String? nextCursor,
  }) {
    return PendingLoadResult._(
      papers: List<PendingPaper>.unmodifiable(papers),
      nextCursor: nextCursor,
      syncState: PendingSyncState.offline,
      message: message,
    );
  }

  factory PendingLoadResult.failure(String message) {
    return PendingLoadResult._(
      papers: const <PendingPaper>[],
      syncState: PendingSyncState.failure,
      message: message,
    );
  }
}

class ReportGenerationOutcome {
  const ReportGenerationOutcome._({
    required this.state,
    required this.message,
    this.retryAllowed = false,
    this.jobId,
  });

  final ReportGenerationState state;
  final String message;
  final bool retryAllowed;
  final String? jobId;

  factory ReportGenerationOutcome.ready({String jobId = 'job-ready'}) {
    return ReportGenerationOutcome._(
      state: ReportGenerationState.ready,
      message: 'Report berhasil dibuat.',
      jobId: jobId,
    );
  }

  factory ReportGenerationOutcome.processing({required String jobId}) {
    return ReportGenerationOutcome._(
      state: ReportGenerationState.processing,
      message: 'Job report masuk antrean Core.',
      jobId: jobId,
    );
  }

  factory ReportGenerationOutcome.quota({
    String message = 'Kuota generasi belum tersedia.',
  }) {
    return ReportGenerationOutcome._(
      state: ReportGenerationState.quota,
      message: message,
      retryAllowed: true,
    );
  }

  factory ReportGenerationOutcome.failed({
    required String message,
    bool retryAllowed = true,
  }) {
    return ReportGenerationOutcome._(
      state: ReportGenerationState.failed,
      message: message,
      retryAllowed: retryAllowed,
    );
  }
}

enum PendingTab { deferred, processing, completed, failed }

abstract interface class PendingRepository {
  Future<PendingLoadResult> loadPending({String? cursor});

  Future<PendingLoadResult> loadProcessing({String? cursor});

  Future<PendingLoadResult> loadCompleted({String? cursor});

  Future<PendingLoadResult> loadFailed({String? cursor});

  Future<ReportGenerationOutcome> generateReport({required String paperId});
}

class PendingViewState {
  const PendingViewState({
    this.papers = const <PendingPaper>[],
    this.deferredPapers = const <PendingPaper>[],
    this.processingPapers = const <PendingPaper>[],
    this.completedPapers = const <PendingPaper>[],
    this.failedPapers = const <PendingPaper>[],
    this.currentTab = PendingTab.deferred,
    this.syncState = PendingSyncState.loading,
    this.deferredSyncState = PendingSyncState.loading,
    this.processingSyncState = PendingSyncState.loading,
    this.completedSyncState = PendingSyncState.loading,
    this.failedSyncState = PendingSyncState.loading,
    this.deferredMessage = '',
    this.processingMessage = '',
    this.completedMessage = '',
    this.failedMessage = '',
    this.deferredCursor,
    this.processingCursor,
    this.completedCursor,
    this.failedCursor,
    this.generationState = ReportGenerationState.idle,
    this.activePaperId,
    this.message = '',
    this.jobId,
    this.retryAllowed = false,
  });

  final List<PendingPaper> papers;
  final List<PendingPaper> deferredPapers;
  final List<PendingPaper> processingPapers;
  final List<PendingPaper> completedPapers;
  final List<PendingPaper> failedPapers;
  final PendingTab currentTab;
  final PendingSyncState syncState;
  final PendingSyncState deferredSyncState;
  final PendingSyncState processingSyncState;
  final PendingSyncState completedSyncState;
  final PendingSyncState failedSyncState;
  final String deferredMessage;
  final String processingMessage;
  final String completedMessage;
  final String failedMessage;
  final String? deferredCursor;
  final String? processingCursor;
  final String? completedCursor;
  final String? failedCursor;
  final ReportGenerationState generationState;
  final String? activePaperId;
  final String message;
  final String? jobId;
  final bool retryAllowed;

  PendingViewState copyWith({
    List<PendingPaper>? papers,
    List<PendingPaper>? deferredPapers,
    List<PendingPaper>? processingPapers,
    List<PendingPaper>? completedPapers,
    List<PendingPaper>? failedPapers,
    PendingTab? currentTab,
    PendingSyncState? syncState,
    PendingSyncState? deferredSyncState,
    PendingSyncState? processingSyncState,
    PendingSyncState? completedSyncState,
    PendingSyncState? failedSyncState,
    String? deferredMessage,
    String? processingMessage,
    String? completedMessage,
    String? failedMessage,
    String? deferredCursor,
    bool clearDeferredCursor = false,
    String? processingCursor,
    bool clearProcessingCursor = false,
    String? completedCursor,
    bool clearCompletedCursor = false,
    String? failedCursor,
    bool clearFailedCursor = false,
    ReportGenerationState? generationState,
    String? activePaperId,
    bool clearActivePaper = false,
    String? message,
    String? jobId,
    bool clearJobId = false,
    bool? retryAllowed,
  }) {
    final activeTab = currentTab ?? this.currentTab;
    final def = deferredPapers ?? this.deferredPapers;
    final proc = processingPapers ?? this.processingPapers;
    final comp = completedPapers ?? this.completedPapers;
    final failed = failedPapers ?? this.failedPapers;
    final resolvedPapers =
        papers ??
        switch (activeTab) {
          PendingTab.deferred => def,
          PendingTab.processing => proc,
          PendingTab.completed => comp,
          PendingTab.failed => failed,
        };
    return PendingViewState(
      papers: resolvedPapers,
      deferredPapers: def,
      processingPapers: proc,
      completedPapers: comp,
      failedPapers: failed,
      currentTab: activeTab,
      syncState: syncState ?? this.syncState,
      deferredSyncState: deferredSyncState ?? this.deferredSyncState,
      processingSyncState: processingSyncState ?? this.processingSyncState,
      completedSyncState: completedSyncState ?? this.completedSyncState,
      failedSyncState: failedSyncState ?? this.failedSyncState,
      deferredMessage: deferredMessage ?? this.deferredMessage,
      processingMessage: processingMessage ?? this.processingMessage,
      completedMessage: completedMessage ?? this.completedMessage,
      failedMessage: failedMessage ?? this.failedMessage,
      deferredCursor: clearDeferredCursor
          ? null
          : (deferredCursor ?? this.deferredCursor),
      processingCursor: clearProcessingCursor
          ? null
          : (processingCursor ?? this.processingCursor),
      completedCursor: clearCompletedCursor
          ? null
          : (completedCursor ?? this.completedCursor),
      failedCursor: clearFailedCursor
          ? null
          : (failedCursor ?? this.failedCursor),
      generationState: generationState ?? this.generationState,
      activePaperId: clearActivePaper
          ? null
          : (activePaperId ?? this.activePaperId),
      message: message ?? this.message,
      jobId: clearJobId ? null : (jobId ?? this.jobId),
      retryAllowed: retryAllowed ?? this.retryAllowed,
    );
  }
}
