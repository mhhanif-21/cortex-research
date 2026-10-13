// Purpose: mendefinisikan laporan library bertipe, filter enam dimensi, dan hasil repositori.
// MVP ini memakai data lokal deterministik; penyimpanan terenkripsi dan FTS produksi termasuk lingkup lanjutan.

import '../../core/utils/date_time.dart';

class LibraryReport {
  const LibraryReport({
    required this.id,
    this.paperId = '',
    this.pipelineVersion = '',
    required this.title,
    required this.authors,
    required this.summary,
    required this.category,
    required this.relevanceTags,
    required this.contributionType,
    required this.publishedAtUtc,
    this.rating,
  });

  final String id;
  final String paperId;
  final String pipelineVersion;
  final String title;
  final String authors;
  final String summary;
  final String category;
  final Set<String> relevanceTags;
  final String contributionType;
  final DateTime publishedAtUtc;
  final int? rating;

  LibraryReport copyWith({int? rating}) {
    return LibraryReport(
      id: id,
      paperId: paperId,
      pipelineVersion: pipelineVersion,
      title: title,
      authors: authors,
      summary: summary,
      category: category,
      relevanceTags: relevanceTags,
      contributionType: contributionType,
      publishedAtUtc: publishedAtUtc,
      rating: rating ?? this.rating,
    );
  }
}

class LibraryFilters {
  const LibraryFilters({
    this.keyword = '',
    this.category,
    this.relevanceTag,
    this.contributionType,
    this.dateFromUtc,
    this.dateToUtc,
    this.minimumRating,
  });

  final String keyword;
  final String? category;
  final String? relevanceTag;
  final String? contributionType;
  final DateTime? dateFromUtc;
  final DateTime? dateToUtc;
  final int? minimumRating;

  bool get isActive =>
      keyword.trim().isNotEmpty ||
      category != null ||
      relevanceTag != null ||
      contributionType != null ||
      dateFromUtc != null ||
      dateToUtc != null ||
      minimumRating != null;

  List<String> get activeLabels => <String>[
    if (keyword.trim().isNotEmpty) 'Keyword: ${keyword.trim()}',
    if (category != null) 'Category: $category',
    if (relevanceTag != null) 'Tag: $relevanceTag',
    if (contributionType != null) 'Contribution: $contributionType',
    if (dateFromUtc != null) 'From: ${_dateLabel(dateFromUtc!)}',
    if (dateToUtc != null) 'To: ${_dateLabel(dateToUtc!)}',
    if (minimumRating != null) 'Minimum rating: $minimumRating',
  ];

  static String _dateLabel(DateTime value) => formatDateYmd(value);
}

enum LibrarySyncState { loading, stale, synced, offline, failure, empty }

enum RatingOutcomeState { saved, conflict, failed }

enum LibraryDeleteOutcomeState { deleted, conflict, failed }

class LibraryPageResult {
  const LibraryPageResult._({
    required this.reports,
    required this.syncState,
    this.nextCursor,
    this.message = '',
  });

  final List<LibraryReport> reports;
  final LibrarySyncState syncState;
  final String? nextCursor;
  final String message;

  factory LibraryPageResult.success(
    List<LibraryReport> reports, {
    String? nextCursor,
  }) {
    return LibraryPageResult._(
      reports: List<LibraryReport>.unmodifiable(reports),
      syncState: reports.isEmpty
          ? LibrarySyncState.empty
          : LibrarySyncState.synced,
      nextCursor: nextCursor,
      message: reports.isEmpty
          ? 'No saved reports yet.'
          : 'Library sync complete.',
    );
  }

  factory LibraryPageResult.offline({
    required List<LibraryReport> reports,
    String message = 'Offline - showing local library.',
  }) {
    return LibraryPageResult._(
      reports: List<LibraryReport>.unmodifiable(reports),
      syncState: LibrarySyncState.offline,
      message: message,
    );
  }

  factory LibraryPageResult.failure(String message) {
    return LibraryPageResult._(
      reports: const <LibraryReport>[],
      syncState: LibrarySyncState.failure,
      message: message,
    );
  }
}

class RatingOutcome {
  const RatingOutcome({required this.state, required this.message});

  final RatingOutcomeState state;
  final String message;

  factory RatingOutcome.saved() => const RatingOutcome(
    state: RatingOutcomeState.saved,
    message: 'Rating saved.',
  );

  factory RatingOutcome.conflict() => const RatingOutcome(
    state: RatingOutcomeState.conflict,
    message: 'Rating conflicts with a newer change.',
  );

  factory RatingOutcome.failed() => const RatingOutcome(
    state: RatingOutcomeState.failed,
    message: 'Rating could not be saved.',
  );
}

class LibraryDeleteOutcome {
  const LibraryDeleteOutcome({required this.state, required this.message});

  final LibraryDeleteOutcomeState state;
  final String message;

  factory LibraryDeleteOutcome.deleted() => const LibraryDeleteOutcome(
    state: LibraryDeleteOutcomeState.deleted,
    message: 'Report deleted.',
  );

  factory LibraryDeleteOutcome.conflict() => const LibraryDeleteOutcome(
    state: LibraryDeleteOutcomeState.conflict,
    message: 'Report changed before deletion.',
  );

  factory LibraryDeleteOutcome.failed() => const LibraryDeleteOutcome(
    state: LibraryDeleteOutcomeState.failed,
    message: 'Report could not be deleted.',
  );
}

abstract interface class LibraryRepository {
  Future<List<LibraryReport>> loadCached();

  /// Memuat satu halaman report dengan filter diteruskan ke API Core.
  Future<LibraryPageResult> fetchPage({
    String? cursor,
    LibraryFilters filters = const LibraryFilters(),
  });

  Future<RatingOutcome> rateReport({
    required String reportId,
    required int rating,
  });

  Future<LibraryDeleteOutcome> deleteReport({required String reportId});
}

class LibraryViewState {
  const LibraryViewState({
    this.reports = const <LibraryReport>[],
    this.syncState = LibrarySyncState.loading,
    this.filters = const LibraryFilters(),
    this.message = '',
    this.ratingReportId,
    this.nextCursor,
    this.isLoadingMore = false,
  });

  final List<LibraryReport> reports;
  final LibrarySyncState syncState;
  final LibraryFilters filters;
  final String message;
  final String? ratingReportId;
  final String? nextCursor;
  final bool isLoadingMore;

  bool get hasMore => nextCursor != null;

  LibraryViewState copyWith({
    List<LibraryReport>? reports,
    LibrarySyncState? syncState,
    LibraryFilters? filters,
    String? message,
    String? ratingReportId,
    String? nextCursor,
    bool clearRatingReport = false,
    bool clearNextCursor = false,
    bool? isLoadingMore,
  }) {
    return LibraryViewState(
      reports: reports ?? this.reports,
      syncState: syncState ?? this.syncState,
      filters: filters ?? this.filters,
      message: message ?? this.message,
      ratingReportId: clearRatingReport
          ? null
          : (ratingReportId ?? this.ratingReportId),
      nextCursor: clearNextCursor ? null : (nextCursor ?? this.nextCursor),
      isLoadingMore: isLoadingMore ?? this.isLoadingMore,
    );
  }
}
