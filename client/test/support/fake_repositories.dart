// Fake deterministik untuk pengujian klien; dipindahkan dari lib sesuai rencana konsolidasi.
// Boundary: seluruh kelas di berkas ini hanya dipakai test dan tidak pernah masuk produksi.

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/features/library/library_models.dart';
import 'package:cortex_research_client/features/notifications/notification_models.dart';
import 'package:cortex_research_client/features/notifications/notification_repository.dart';
import 'package:cortex_research_client/features/pending/pending_models.dart';
import 'package:cortex_research_client/features/reader/reader_models.dart';
import 'package:cortex_research_client/features/reader/reader_preferences.dart';
import 'package:cortex_research_client/features/settings/core_settings_repository.dart';
import 'package:cortex_research_client/features/settings/settings_models.dart';
import 'package:cortex_research_client/features/today/today_models.dart';
import 'package:cortex_research_client/features/today/today_repository.dart';
import 'package:cortex_research_client/features/triage/triage_models.dart';

import 'fixtures.dart';

class FakeNotificationRepository implements NotificationRepository {
  FakeNotificationRepository({List<NotificationEvent>? initial})
    : _notifications = List<NotificationEvent>.from(
        initial ?? const <NotificationEvent>[],
      );

  final List<NotificationEvent> _notifications;

  @override
  Future<List<NotificationEvent>> load() async {
    return List<NotificationEvent>.unmodifiable(_notifications);
  }

  @override
  Future<NotificationPage> loadPage({String? cursor, int pageSize = 25}) async {
    final start = cursor == null ? 0 : int.parse(cursor);
    final end = (start + pageSize).clamp(0, _notifications.length).toInt();
    return NotificationPage(
      items: _notifications.sublist(start, end),
      nextCursor: end < _notifications.length ? '$end' : null,
      unreadCount: _notifications.where((item) => !item.isRead).length,
    );
  }

  @override
  Future<bool> persistBeforePush(
    NotificationEvent event, {
    required bool pushSucceeds,
  }) async {
    if (_notifications.any(
      (candidate) => candidate.notificationId == event.notificationId,
    )) {
      return false;
    }
    _notifications.insert(0, event.copyWith(pushFailed: !pushSucceeds));
    return true;
  }

  @override
  Future<void> markRead(String notificationId) async {
    final index = _notifications.indexWhere(
      (candidate) => candidate.notificationId == notificationId,
    );
    if (index < 0) return;
    _notifications[index] = _notifications[index].copyWith(isRead: true);
  }

  @override
  Future<int> markAllRead() async {
    for (var index = 0; index < _notifications.length; index++) {
      _notifications[index] = _notifications[index].copyWith(isRead: true);
    }
    return 0;
  }
}

class FakeReaderPreferencesRepository implements ReaderPreferencesRepository {
  FakeReaderPreferencesRepository({ReaderPreferences? saved})
    : saved = saved ?? const ReaderPreferences();

  ReaderPreferences saved;

  @override
  Future<ReaderPreferences> load() async => saved;

  @override
  Future<ReaderPreferences> save(ReaderPreferences preferences) async {
    saved = preferences;
    return saved;
  }
}

typedef ReaderRatingHandler =
    Future<ReaderRatingOutcome> Function(String reportId, int rating);
typedef ReaderDeleteHandler =
    Future<ReaderDeleteOutcome> Function(String reportId);

class FakeReaderRepository implements ReaderRepository {
  FakeReaderRepository({
    List<ReaderReport>? reports,
    this.ratingHandler,
    this.deleteHandler,
  }) : reports = List<ReaderReport>.unmodifiable(
         reports ?? ReaderFixtures.reports(),
       );

  final List<ReaderReport> reports;
  final ReaderRatingHandler? ratingHandler;
  final ReaderDeleteHandler? deleteHandler;
  final List<String> deletedReportIds = <String>[];

  @override
  Future<ReaderReport?> loadCached(String reportId) async {
    for (final report in reports) {
      if (report.id == reportId) return report;
    }
    return null;
  }

  @override
  Future<ReaderRatingOutcome> rateReport({
    required String reportId,
    required int rating,
  }) async {
    if (ratingHandler != null) return ratingHandler!(reportId, rating);
    return ReaderRatingOutcome.saved();
  }

  @override
  Future<ReaderDeleteOutcome> deleteReport(String reportId) async {
    deletedReportIds.add(reportId);
    if (deleteHandler != null) return deleteHandler!(reportId);
    return ReaderDeleteOutcome.success();
  }
}

typedef LibraryPageHandler =
    Future<LibraryPageResult> Function(String? cursor, LibraryFilters filters);
typedef LibraryRatingHandler =
    Future<RatingOutcome> Function(String reportId, int rating);
typedef LibraryDeleteHandler =
    Future<LibraryDeleteOutcome> Function(String reportId);

class FakeLibraryRepository implements LibraryRepository {
  FakeLibraryRepository({
    List<LibraryReport>? cachedReports,
    this.facets,
    this.pageHandler,
    this.ratingHandler,
    this.deleteHandler,
  }) : cachedReports = List<LibraryReport>.unmodifiable(
         cachedReports ?? LibraryFixtures.reports(),
       );

  final List<LibraryReport> cachedReports;
  final LibraryFacets? facets;
  final LibraryPageHandler? pageHandler;
  final LibraryRatingHandler? ratingHandler;
  final LibraryDeleteHandler? deleteHandler;
  final List<String> ratedReportIds = <String>[];
  final List<String?> requestedCursors = <String?>[];
  final List<LibraryFilters> requestedFilters = <LibraryFilters>[];

  @override
  Future<List<LibraryReport>> loadCached() async => cachedReports;

  /// Mengembalikan facet pustaka yang berasal dari data fixture.
  @override
  Future<LibraryFacets?> loadFacets() async =>
      facets ??
      LibraryFacets(
        categories: cachedReports
            .map((report) => report.category)
            .toSet()
            .toList(),
        formats: cachedReports
            .map((report) => report.pipelineVersion)
            .where((version) => version.isNotEmpty)
            .toSet()
            .map(
              (version) =>
                  LibraryFormatOption(pipelineVersion: version, label: version),
            )
            .toList(growable: false),
      );

  @override
  Future<LibraryPageResult> fetchPage({
    String? cursor,
    LibraryFilters filters = const LibraryFilters(),
  }) async {
    requestedCursors.add(cursor);
    requestedFilters.add(filters);
    if (pageHandler != null) return pageHandler!(cursor, filters);
    return LibraryPageResult.success(_filter(cachedReports, filters));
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

  /// Meniru filter server agar pengujian alur paginasi tetap deterministik.
  static List<LibraryReport> _filter(
    List<LibraryReport> reports,
    LibraryFilters filters,
  ) {
    final keyword = filters.keyword.trim().toLowerCase();
    return reports
        .where((report) {
          final text = '${report.title} ${report.authors} ${report.summary}'
              .toLowerCase();
          return (keyword.isEmpty || text.contains(keyword)) &&
              (filters.category == null ||
                  report.category == filters.category) &&
              (filters.pipelineVersion == null ||
                  report.pipelineVersion == filters.pipelineVersion);
        })
        .toList(growable: false);
  }
}

typedef PendingGenerationHandler =
    Future<ReportGenerationOutcome> Function(String paperId);

class FakePendingRepository implements PendingRepository {
  FakePendingRepository({
    List<PendingPaper>? papers,
    List<PendingPaper>? processingPapers,
    List<PendingPaper>? completedPapers,
    List<PendingPaper>? failedPapers,
    this.loadResult,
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
       _failedPapers = failedPapers != null
           ? List<PendingPaper>.unmodifiable(failedPapers)
           : const <PendingPaper>[];

  final List<PendingPaper> papers;
  final List<PendingPaper> _processingPapers;
  final List<PendingPaper> _completedPapers;
  final List<PendingPaper> _failedPapers;
  final PendingLoadResult? loadResult;
  final PendingGenerationHandler? generationHandler;
  final List<String> generatedPaperIds = <String>[];

  @override
  Future<PendingLoadResult> loadPending({String? cursor}) async {
    return loadResult ?? PendingLoadResult.success(papers);
  }

  @override
  Future<PendingLoadResult> loadProcessing({String? cursor}) async {
    return PendingLoadResult.success(_processingPapers);
  }

  @override
  Future<PendingLoadResult> loadCompleted({String? cursor}) async {
    return PendingLoadResult.success(_completedPapers);
  }

  @override
  Future<PendingLoadResult> loadFailed({String? cursor}) async {
    return PendingLoadResult.success(_failedPapers);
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

class FakeTodayRepository implements TodayRepository {
  FakeTodayRepository({List<DailyPaper>? cachedPapers, this.refreshHandler})
    : cachedPapers = List<DailyPaper>.unmodifiable(
        cachedPapers ?? TodayFixtures.papers(),
      );

  final List<DailyPaper> cachedPapers;
  final Future<ApiResult<TodaySnapshot>> Function()? refreshHandler;
  int refreshCalls = 0;

  @override
  Future<List<DailyPaper>> loadCached() async => cachedPapers;

  @override
  Future<ApiResult<TodaySnapshot>> refresh({String? targetDate}) async {
    refreshCalls += 1;
    if (refreshHandler != null) {
      return refreshHandler!();
    }
    return ApiResult.success(
      TodaySnapshot(
        papers: cachedPapers,
        fetchedAtUtc: DateTime.utc(2026, 8, 17, 1),
      ),
    );
  }
}

class FakeSettingsRepository implements SettingsRepository {
  FakeSettingsRepository({required this.saved});

  SettingsSnapshot saved;

  @override
  Future<SettingsSnapshot> save(SettingsSnapshot settings) async {
    saved = settings.copyWith(version: saved.version + 1);
    return saved;
  }
}

class FakeTriageOutbox implements TriageOutbox {
  final Map<String, TriageMutation> _mutations = <String, TriageMutation>{};

  List<TriageMutation> get stagedMutations => _mutations.values
      .where((mutation) => mutation.status == TriageMutationStatus.staged)
      .toList(growable: false);

  List<TriageMutation> get pendingSyncMutations => _mutations.values
      .where((mutation) => mutation.status == TriageMutationStatus.pendingSync)
      .toList(growable: false);

  List<TriageMutation> get cancelledMutations => _mutations.values
      .where((mutation) => mutation.status == TriageMutationStatus.cancelled)
      .toList(growable: false);

  @override
  Future<void> stage(TriageMutation mutation) async {
    _mutations[mutation.id] = mutation;
  }

  @override
  Future<void> release(String mutationId) async {
    final mutation = _mutations[mutationId];
    if (mutation == null || mutation.status != TriageMutationStatus.staged) {
      return;
    }
    _mutations[mutationId] = mutation.copyWith(
      status: TriageMutationStatus.pendingSync,
    );
  }

  @override
  Future<void> cancel(String mutationId) async {
    final mutation = _mutations[mutationId];
    if (mutation == null || mutation.status != TriageMutationStatus.staged) {
      return;
    }
    _mutations[mutationId] = mutation.copyWith(
      status: TriageMutationStatus.cancelled,
    );
  }
}
