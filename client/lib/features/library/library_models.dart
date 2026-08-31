// Purpose: define typed library reports, six-dimensional filters, and repository outcomes.
// Boundary: this MVP uses local deterministic data; encrypted storage and production FTS are later scope.

class LibraryReport {
  const LibraryReport({
    required this.id,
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
    if (keyword.trim().isNotEmpty) 'kata: ${keyword.trim()}',
    if (category != null) 'kategori: $category',
    if (relevanceTag != null) 'tag: $relevanceTag',
    if (contributionType != null) 'kontribusi: $contributionType',
    if (dateFromUtc != null) 'dari: ${_dateLabel(dateFromUtc!)}',
    if (dateToUtc != null) 'sampai: ${_dateLabel(dateToUtc!)}',
    if (minimumRating != null) 'rating minimum: $minimumRating',
  ];

  static String _dateLabel(DateTime value) =>
      value.toIso8601String().substring(0, 10);
}

class LibraryFilterEngine {
  const LibraryFilterEngine._();

  static List<LibraryReport> apply(
    Iterable<LibraryReport> reports,
    LibraryFilters filters,
  ) {
    final keyword = filters.keyword.trim().toLowerCase();
    return reports
        .where((report) {
          final text = '${report.title} ${report.authors} ${report.summary}'
              .toLowerCase();
          final matchesKeyword = keyword.isEmpty || text.contains(keyword);
          final matchesCategory =
              filters.category == null || report.category == filters.category;
          final matchesTag =
              filters.relevanceTag == null ||
              report.relevanceTags.contains(filters.relevanceTag);
          final matchesContribution =
              filters.contributionType == null ||
              report.contributionType == filters.contributionType;
          final publishedDate = DateTime.utc(
            report.publishedAtUtc.year,
            report.publishedAtUtc.month,
            report.publishedAtUtc.day,
          );
          final matchesFrom =
              filters.dateFromUtc == null ||
              !publishedDate.isBefore(_dateOnly(filters.dateFromUtc!));
          final matchesTo =
              filters.dateToUtc == null ||
              !publishedDate.isAfter(_dateOnly(filters.dateToUtc!));
          final matchesRating =
              filters.minimumRating == null ||
              (report.rating != null &&
                  report.rating! >= filters.minimumRating!);
          return matchesKeyword &&
              matchesCategory &&
              matchesTag &&
              matchesContribution &&
              matchesFrom &&
              matchesTo &&
              matchesRating;
        })
        .toList(growable: false);
  }

  static DateTime _dateOnly(DateTime value) =>
      DateTime.utc(value.year, value.month, value.day);
}

enum LibrarySyncState { loading, stale, synced, offline, failure, empty }

enum RatingOutcomeState { saved, conflict, failed }

enum LibraryDeleteOutcomeState { deleted, conflict, failed }

class LibraryRefreshResult {
  const LibraryRefreshResult._({
    required this.reports,
    required this.syncState,
    this.message = '',
  });

  final List<LibraryReport> reports;
  final LibrarySyncState syncState;
  final String message;

  factory LibraryRefreshResult.success(List<LibraryReport> reports) {
    return LibraryRefreshResult._(
      reports: List<LibraryReport>.unmodifiable(reports),
      syncState: reports.isEmpty
          ? LibrarySyncState.empty
          : LibrarySyncState.synced,
      message: reports.isEmpty
          ? 'Belum ada report tersimpan.'
          : 'Sinkronisasi library selesai.',
    );
  }

  factory LibraryRefreshResult.offline({
    required List<LibraryReport> reports,
    String message = 'Offline - menampilkan library lokal.',
  }) {
    return LibraryRefreshResult._(
      reports: List<LibraryReport>.unmodifiable(reports),
      syncState: LibrarySyncState.offline,
      message: message,
    );
  }

  factory LibraryRefreshResult.failure(String message) {
    return LibraryRefreshResult._(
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
    message: 'Rating tersimpan.',
  );

  factory RatingOutcome.conflict() => const RatingOutcome(
    state: RatingOutcomeState.conflict,
    message: 'Rating bentrok dengan perubahan terbaru.',
  );

  factory RatingOutcome.failed() => const RatingOutcome(
    state: RatingOutcomeState.failed,
    message: 'Rating belum dapat disimpan.',
  );
}

class LibraryDeleteOutcome {
  const LibraryDeleteOutcome({required this.state, required this.message});

  final LibraryDeleteOutcomeState state;
  final String message;

  factory LibraryDeleteOutcome.deleted() => const LibraryDeleteOutcome(
    state: LibraryDeleteOutcomeState.deleted,
    message: 'Report dihapus.',
  );

  factory LibraryDeleteOutcome.conflict() => const LibraryDeleteOutcome(
    state: LibraryDeleteOutcomeState.conflict,
    message: 'Report berubah sebelum dihapus.',
  );

  factory LibraryDeleteOutcome.failed() => const LibraryDeleteOutcome(
    state: LibraryDeleteOutcomeState.failed,
    message: 'Report belum dapat dihapus.',
  );
}

abstract interface class LibraryRepository {
  Future<List<LibraryReport>> loadCached();

  Future<LibraryRefreshResult> refresh();

  Future<RatingOutcome> rateReport({
    required String reportId,
    required int rating,
  });

  Future<LibraryDeleteOutcome> deleteReport({required String reportId});
}

typedef LibraryRefreshHandler = Future<LibraryRefreshResult> Function();
typedef LibraryRatingHandler =
    Future<RatingOutcome> Function(String reportId, int rating);
typedef LibraryDeleteHandler = Future<LibraryDeleteOutcome> Function(
  String reportId,
);

class FakeLibraryRepository implements LibraryRepository {
  FakeLibraryRepository({
    List<LibraryReport>? cachedReports,
    this.refreshHandler,
    this.ratingHandler,
    this.deleteHandler,
  }) : cachedReports = List<LibraryReport>.unmodifiable(
         cachedReports ?? LibraryFixtures.reports(),
       );

  final List<LibraryReport> cachedReports;
  final LibraryRefreshHandler? refreshHandler;
  final LibraryRatingHandler? ratingHandler;
  final LibraryDeleteHandler? deleteHandler;
  final List<String> ratedReportIds = <String>[];

  @override
  Future<List<LibraryReport>> loadCached() async => cachedReports;

  @override
  Future<LibraryRefreshResult> refresh() async {
    if (refreshHandler != null) return refreshHandler!();
    return LibraryRefreshResult.success(cachedReports);
  }

  @override
  Future<RatingOutcome> rateReport({
    required String reportId,
    required int rating,
  }) async {
    ratedReportIds.add(reportId);
    if (ratingHandler != null) return ratingHandler!(reportId, rating);
    return RatingOutcome.saved();
  }

  @override
  Future<LibraryDeleteOutcome> deleteReport({required String reportId}) async {
    if (deleteHandler != null) return deleteHandler!(reportId);
    return LibraryDeleteOutcome.deleted();
  }
}

class LibraryViewState {
  const LibraryViewState({
    this.reports = const <LibraryReport>[],
    this.syncState = LibrarySyncState.loading,
    this.filters = const LibraryFilters(),
    this.message = '',
    this.ratingReportId,
  });

  final List<LibraryReport> reports;
  final LibrarySyncState syncState;
  final LibraryFilters filters;
  final String message;
  final String? ratingReportId;

  LibraryViewState copyWith({
    List<LibraryReport>? reports,
    LibrarySyncState? syncState,
    LibraryFilters? filters,
    String? message,
    String? ratingReportId,
    bool clearRatingReport = false,
  }) {
    return LibraryViewState(
      reports: reports ?? this.reports,
      syncState: syncState ?? this.syncState,
      filters: filters ?? this.filters,
      message: message ?? this.message,
      ratingReportId: clearRatingReport
          ? null
          : (ratingReportId ?? this.ratingReportId),
    );
  }
}

class LibraryFixtures {
  static List<LibraryReport> reports() {
    return <LibraryReport>[
      LibraryReport(
        id: 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
        title: 'Reliable Retrieval for Small Research Teams',
        authors: 'A. Rahman, B. Lee',
        summary:
            'Retrieval quality and evidence coverage for practical research workflows.',
        category: 'machine-learning',
        relevanceTags: <String>{'retrieval', 'evidence'},
        contributionType: 'method',
        publishedAtUtc: DateTime.utc(2026, 8, 17),
        rating: 9,
      ),
      LibraryReport(
        id: 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb',
        title: 'Safe Checkpoints for Agentic Systems',
        authors: 'C. Sari, D. Smith',
        summary: 'A benchmark for bounded tool use and recovery.',
        category: 'artificial-intelligence',
        relevanceTags: <String>{'agents', 'safety'},
        contributionType: 'benchmark',
        publishedAtUtc: DateTime.utc(2026, 8, 10),
        rating: 7,
      ),
      LibraryReport(
        id: 'cccccccc-cccc-cccc-cccc-cccccccccccc',
        title: 'Offline Evaluation Notes',
        authors: 'D. Wijaya',
        summary: 'A dataset and protocol for offline evaluation.',
        category: 'machine-learning',
        relevanceTags: <String>{'evaluation', 'evidence'},
        contributionType: 'dataset',
        publishedAtUtc: DateTime.utc(2026, 7, 20),
        rating: null,
      ),
    ];
  }
}
