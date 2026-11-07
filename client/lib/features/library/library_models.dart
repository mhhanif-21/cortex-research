// Purpose: mendefinisikan laporan pustaka, dua filter, dan hasil repositori.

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

/// Menetapkan urutan tampilan daftar laporan pustaka.
enum LibrarySortOrder { newest, oldest, highestRated }

/// Menyediakan label ringkas untuk setiap urutan laporan.
extension LibrarySortOrderLabel on LibrarySortOrder {
  /// Mengembalikan label urutan yang ditampilkan pada kontrol sort.
  String get label => switch (this) {
    LibrarySortOrder.newest => 'Newest first',
    LibrarySortOrder.oldest => 'Oldest first',
    LibrarySortOrder.highestRated => 'Highest rated',
  };
}

/// Menggabungkan pencarian, kategori, format, dan urutan laporan.
class LibraryFilters {
  /// Membuat kombinasi filter dengan nilai bawaan tanpa filter aktif.
  const LibraryFilters({
    this.keyword = '',
    this.category,
    this.pipelineVersion,
    this.formatId,
    this.sort = LibrarySortOrder.newest,
  });

  final String keyword;
  final String? category;
  final String? pipelineVersion;
  final String? formatId;
  final LibrarySortOrder sort;

  bool get isActive =>
      keyword.trim().isNotEmpty ||
      category != null ||
      pipelineVersion != null ||
      sort != LibrarySortOrder.newest;

  List<String> get activeLabels => <String>[
    if (keyword.trim().isNotEmpty) 'Keyword: ${keyword.trim()}',
    if (category != null) 'Category: $category',
    if (pipelineVersion != null) 'Report format: $pipelineVersion',
    if (sort != LibrarySortOrder.newest) 'Sort: ${sort.label}',
  ];

  /// Mengganti kata kunci tanpa mengubah filter lain.
  LibraryFilters withKeyword(String keyword) => LibraryFilters(
    keyword: keyword,
    category: category,
    pipelineVersion: pipelineVersion,
    formatId: formatId,
    sort: sort,
  );

  /// Mengganti urutan tanpa mengubah filter lain.
  LibraryFilters withSort(LibrarySortOrder sort) => LibraryFilters(
    keyword: keyword,
    category: category,
    pipelineVersion: pipelineVersion,
    formatId: formatId,
    sort: sort,
  );
}

/// Menampung kategori dan format dari seluruh pustaka pengguna.
class LibraryFacets {
  const LibraryFacets({
    this.categories = const <String>[],
    this.formats = const <LibraryFormatOption>[],
  });

  final List<String> categories;
  final List<LibraryFormatOption> formats;
}

/// Menyediakan pipeline dan label untuk satu opsi format laporan.
class LibraryFormatOption {
  const LibraryFormatOption({
    required this.pipelineVersion,
    required this.label,
    this.formatId,
  });

  final String pipelineVersion;
  final String label;
  final String? formatId;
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

  /// Membaca opsi filter lengkap dari pustaka akun.
  Future<LibraryFacets?> loadFacets();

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
