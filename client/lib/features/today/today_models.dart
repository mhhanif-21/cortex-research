// Purpose: define typed Today list data and visible synchronization states.
// Boundary: models are local client contracts and contain no provider payloads.

enum PaperStatus { newPaper, accepted, deferred, rejected, processing }

extension PaperStatusLifecycle on PaperStatus {
  bool get isFinal => this == PaperStatus.accepted ||
      this == PaperStatus.rejected ||
      this == PaperStatus.deferred;

  String get displayLabel {
    switch (this) {
      case PaperStatus.newPaper:
        return 'baru';
      case PaperStatus.accepted:
        return 'diterima';
      case PaperStatus.deferred:
        return 'ditunda';
      case PaperStatus.rejected:
        return 'ditolak';
      case PaperStatus.processing:
        return 'diproses';
    }
  }
}

enum SyncState { loading, synced, stale, offline, pendingSync, conflict, failure, empty }

class DailyPaper {
  const DailyPaper({
    required this.id,
    required this.title,
    required this.authors,
    required this.topic,
    required this.abstractSnippet,
    required this.category,
    required this.sourceUrl,
    this.status = PaperStatus.newPaper,
    this.reportId,
  });

  final String id;
  final String title;
  final String authors;
  final String topic;
  final String abstractSnippet;
  final String category;
  final String sourceUrl;
  final PaperStatus status;
  final String? reportId;

  DailyPaper copyWith({PaperStatus? status, String? reportId}) {
    return DailyPaper(
      id: id,
      title: title,
      authors: authors,
      topic: topic,
      abstractSnippet: abstractSnippet,
      category: category,
      sourceUrl: sourceUrl,
      status: status ?? this.status,
      reportId: reportId ?? this.reportId,
    );
  }
}

class TodaySnapshot {
  const TodaySnapshot({required this.papers, required this.fetchedAtUtc});

  final List<DailyPaper> papers;
  final DateTime fetchedAtUtc;
}

class TodayViewState {
  const TodayViewState({
    this.papers = const <DailyPaper>[],
    this.syncState = SyncState.loading,
    this.message = '',
    this.isRefreshing = false,
  });

  final List<DailyPaper> papers;
  final SyncState syncState;
  final String message;
  final bool isRefreshing;

  int get triagedCount => papers.where((paper) => paper.status != PaperStatus.newPaper).length;

  TodayViewState copyWith({
    List<DailyPaper>? papers,
    SyncState? syncState,
    String? message,
    bool? isRefreshing,
  }) {
    return TodayViewState(
      papers: papers ?? this.papers,
      syncState: syncState ?? this.syncState,
      message: message ?? this.message,
      isRefreshing: isRefreshing ?? this.isRefreshing,
    );
  }
}

class TodayFixtures {
  static const firstPaperId = '11111111-1111-1111-1111-111111111111';
  static const secondPaperId = '22222222-2222-2222-2222-222222222222';

  static List<DailyPaper> papers() {
    return const <DailyPaper>[
      DailyPaper(
        id: firstPaperId,
        title: 'Reliable Retrieval for Small Research Teams',
        authors: 'A. Rahman, B. Lee',
        topic: 'Retrieval-augmented generation',
        abstractSnippet: 'A practical study of retrieval quality and evidence coverage.',
        category: 'machine-learning',
        sourceUrl: 'https://arxiv.org/abs/2501.00001',
      ),
      DailyPaper(
        id: secondPaperId,
        title: 'Evaluating Agentic Workflows with Safe Checkpoints',
        authors: 'C. Sari, D. Smith',
        topic: 'Agentic systems',
        abstractSnippet: 'A benchmark for bounded tool use, lineage, and recovery.',
        category: 'artificial-intelligence',
        sourceUrl: 'https://arxiv.org/abs/2501.00002',
        status: PaperStatus.accepted,
      ),
    ];
  }
}
