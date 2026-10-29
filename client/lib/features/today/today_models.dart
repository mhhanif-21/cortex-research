// Purpose: mendefinisikan data daftar Today bertipe dan state sinkronisasi yang terlihat.
// Model adalah kontrak klien lokal dan tidak memuat muatan penyedia.

enum PaperStatus {
  newPaper,
  accepted,
  processing,
  deferred,
  rejected,
  reportFailed,
  selectedByAi,
}

enum SyncState {
  loading,
  synced,
  stale,
  offline,
  pendingSync,
  conflict,
  failure,
  empty,
}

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
    this.translationStatus,
    this.abstractEnglish,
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
  final String? translationStatus;
  final String? abstractEnglish;

  DailyPaper copyWith({
    PaperStatus? status,
    String? reportId,
    String? translationStatus,
    String? abstractEnglish,
  }) {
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
      translationStatus: translationStatus ?? this.translationStatus,
      abstractEnglish: abstractEnglish ?? this.abstractEnglish,
    );
  }
}

class TodaySnapshot {
  const TodaySnapshot({
    required this.papers,
    required this.fetchedAtUtc,
    this.canSelect = false,
    this.expiresAt,
  });

  final List<DailyPaper> papers;
  final DateTime fetchedAtUtc;
  final bool canSelect;
  final DateTime? expiresAt;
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

  int get triagedCount =>
      papers.where((paper) => paper.status != PaperStatus.newPaper).length;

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
