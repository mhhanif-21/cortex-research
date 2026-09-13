// Purpose: define the typed Pending screen, local job, and fake repository contracts.
// Boundary: this MVP models deterministic client state; report worker execution is out of scope.

import '../today/today_models.dart';

class PendingPaper {
  const PendingPaper({
    required this.paper,
    required this.deferredAtUtc,
    this.jobId,
    this.reportId,
    this.nextAttemptAt,
  });

  final DailyPaper paper;
  final DateTime deferredAtUtc;
  final String? jobId;
  final String? reportId;
  final DateTime? nextAttemptAt;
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

enum PendingTab { deferred, processing, completed }

abstract interface class PendingRepository {
  Future<PendingLoadResult> loadPending();

  Future<PendingLoadResult> loadProcessing();

  Future<PendingLoadResult> loadCompleted();

  Future<ReportGenerationOutcome> generateReport({required String paperId});
}

typedef PendingGenerationHandler =
    Future<ReportGenerationOutcome> Function(String paperId);

/// Deterministic repository for the local mobile MVP and widget tests.
class FakePendingRepository implements PendingRepository {
  FakePendingRepository({
    List<PendingPaper>? papers,
    List<PendingPaper>? processingPapers,
    List<PendingPaper>? completedPapers,
    PendingLoadResult? loadResult,
    this.generationHandler,
  }) : papers = List<PendingPaper>.unmodifiable(
         papers ?? PendingFixtures.papers(),
       ),
       _processingPapers = processingPapers != null
           ? List<PendingPaper>.unmodifiable(processingPapers)
           : const <PendingPaper>[],
       _completedPapers = completedPapers != null
           ? List<PendingPaper>.unmodifiable(completedPapers)
           : const <PendingPaper>[],
       loadResult = loadResult;

  final List<PendingPaper> papers;
  final List<PendingPaper> _processingPapers;
  final List<PendingPaper> _completedPapers;
  final PendingLoadResult? loadResult;
  final PendingGenerationHandler? generationHandler;
  final List<String> generatedPaperIds = <String>[];

  @override
  Future<PendingLoadResult> loadPending() async {
    return loadResult ?? PendingLoadResult.success(papers);
  }

  @override
  Future<PendingLoadResult> loadProcessing() async {
    return PendingLoadResult.success(_processingPapers);
  }

  @override
  Future<PendingLoadResult> loadCompleted() async {
    return PendingLoadResult.success(_completedPapers);
  }

  @override
  Future<ReportGenerationOutcome> generateReport({
    required String paperId,
  }) async {
    generatedPaperIds.add(paperId);
    if (generationHandler != null) return generationHandler!(paperId);
    return ReportGenerationOutcome.ready();
  }
}

class PendingViewState {
  const PendingViewState({
    this.papers = const <PendingPaper>[],
    this.deferredPapers = const <PendingPaper>[],
    this.processingPapers = const <PendingPaper>[],
    this.completedPapers = const <PendingPaper>[],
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
    final resolvedPapers = papers ?? switch (activeTab) {
      PendingTab.deferred => def,
      PendingTab.processing => proc,
      PendingTab.completed => comp,
    };
    return PendingViewState(
      papers: resolvedPapers,
      deferredPapers: def,
      processingPapers: proc,
      completedPapers: comp,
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

class PendingFixtures {
  static List<PendingPaper> papers() {
    final fixtures = TodayFixtures.papers();
    return <PendingPaper>[
      PendingPaper(
        paper: fixtures.first.copyWith(status: PaperStatus.deferred),
        deferredAtUtc: DateTime.utc(2026, 8, 17, 2),
      ),
    ];
  }
}
