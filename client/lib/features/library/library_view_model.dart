// Purpose: coordinate local-first library loading, combined filters, and rating mutations.
// Boundary: repository outcomes are typed; no raw transport/provider payload reaches the UI.

import 'package:flutter/foundation.dart';

import 'library_models.dart';

class LibraryViewModel extends ChangeNotifier {
  LibraryViewModel({required this.repository});

  final LibraryRepository repository;
  LibraryViewState state = const LibraryViewState();
  List<LibraryReport> _allReports = const <LibraryReport>[];
  bool _hasLoaded = false;

  List<String> get categories =>
      _allReports.map((report) => report.category).toSet().toList()..sort();

  List<String> get relevanceTags =>
      _allReports.expand((report) => report.relevanceTags).toSet().toList()
        ..sort();

  List<String> get contributionTypes =>
      _allReports.map((report) => report.contributionType).toSet().toList()
        ..sort();

  Future<void> load({bool forceRefresh = false}) async {
    if (_hasLoaded && !forceRefresh) return;
    _hasLoaded = true;
    final cached = await repository.loadCached();
    if (cached.isNotEmpty) {
      _allReports = List<LibraryReport>.from(cached);
      _publish(
        syncState: LibrarySyncState.stale,
        message: 'Data library lokal ditampilkan sebelum refresh.',
      );
    }
    await refresh();
  }

  Future<void> refresh() async {
    final refreshed = await repository.refresh();
    // Failure/offline-without-payload is non-authoritative: the last known
    // local cache remains the usable source and must not be erased by an
    // empty transport result (FR-UI-009, UI-SYNC-001).
    final keepsLocalCache =
        refreshed.syncState == LibrarySyncState.failure ||
        (refreshed.syncState == LibrarySyncState.offline &&
            refreshed.reports.isEmpty);
    if (keepsLocalCache) {
      _publish(syncState: refreshed.syncState, message: refreshed.message);
      return;
    }
    _allReports = List<LibraryReport>.from(refreshed.reports);
    _publish(syncState: refreshed.syncState, message: refreshed.message);
  }

  void setFilters(LibraryFilters filters) {
    _publish(filters: filters, message: _filterMessage(filters));
  }

  void setKeyword(String keyword) {
    setFilters(
      LibraryFilters(
        keyword: keyword,
        category: state.filters.category,
        relevanceTag: state.filters.relevanceTag,
        contributionType: state.filters.contributionType,
        dateFromUtc: state.filters.dateFromUtc,
        dateToUtc: state.filters.dateToUtc,
        minimumRating: state.filters.minimumRating,
      ),
    );
  }

  void clearFilters() => setFilters(const LibraryFilters());

  Future<void> rateReport(String reportId, int rating) async {
    if (rating < 1 || rating > 10) {
      _publish(message: 'Rating harus berada di antara 1 dan 10.');
      return;
    }
    state = state.copyWith(
      ratingReportId: reportId,
      message: 'Menyimpan rating...',
    );
    notifyListeners();
    final outcome = await repository.rateReport(
      reportId: reportId,
      rating: rating,
    );
    if (outcome.state == RatingOutcomeState.saved) {
      _allReports = _allReports
          .map(
            (report) => report.id == reportId
                ? report.copyWith(rating: rating)
                : report,
          )
          .toList(growable: false);
    }
    _publish(message: outcome.message, clearRatingReport: true);
  }

  Future<void> deleteReport(String reportId) async {
    final outcome = await repository.deleteReport(reportId: reportId);
    if (outcome.state == LibraryDeleteOutcomeState.deleted) {
      _allReports = _allReports
          .where((report) => report.id != reportId)
          .toList(growable: false);
    }
    _publish(message: outcome.message);
  }

  void _publish({
    LibrarySyncState? syncState,
    LibraryFilters? filters,
    String? message,
    bool clearRatingReport = false,
  }) {
    final nextFilters = filters ?? state.filters;
    state = state.copyWith(
      reports: LibraryFilterEngine.apply(_allReports, nextFilters),
      syncState: syncState ?? state.syncState,
      filters: nextFilters,
      message: message ?? state.message,
      clearRatingReport: clearRatingReport,
    );
    notifyListeners();
  }

  String _filterMessage(LibraryFilters filters) {
    // Filtering is local-only. Do not replace a refresh failure message with
    // filter copy, otherwise the user loses the sync/last-known-cache context.
    if (state.syncState == LibrarySyncState.failure &&
        state.message.isNotEmpty) {
      return state.message;
    }
    return filters.isActive
        ? '${filters.activeLabels.length} filter aktif.'
        : 'Semua report ditampilkan.';
  }
}
