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
  });

  final List<PendingPaper> papers;
  final PendingSyncState syncState;
  final String message;

  factory PendingLoadResult.success(List<PendingPaper> papers) {
    return PendingLoadResult._(
      papers: List<PendingPaper>.unmodifiable(papers),
      syncState: papers.isEmpty
          ? PendingSyncState.empty
          : PendingSyncState.ready,
    );
  }

  factory PendingLoadResult.offline({
    required List<PendingPaper> papers,
    String message = 'Offline - menampilkan paper tertunda dari lokal.',
  }) {
    return PendingLoadResult._(
      papers: List<PendingPaper>.unmodifiable(papers),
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
  Future<PendingLoadResult> loadPending();

  Future<PendingLoadResult> loadProcessing();

  Future<PendingLoadResult> loadCompleted();

  Future<PendingLoadResult> loadFailed();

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
