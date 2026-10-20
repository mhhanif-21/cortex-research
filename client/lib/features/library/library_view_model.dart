// Purpose: mengoordinasikan halaman library berbasis server, filter gabungan, dan mutasi penilaian.
// Filter dan kursor dikirim ke repositori; hanya hasil bertipe yang mencapai UI.

import 'package:flutter/foundation.dart';

import '../report_pipeline/report_pipeline_models.dart';
import 'library_models.dart';

class LibraryViewModel extends ChangeNotifier {
  /// Membuat view model dengan repositori wajib untuk filter dan paginasi server.
  LibraryViewModel({required this.repository});

  final LibraryRepository repository;

  LibraryViewState state = const LibraryViewState();

  LibraryFacets? _facets;
  bool _hasLoaded = false;

  /// Nomor urut permintaan agar respons lama tidak menimpa filter terbaru.
  int _requestEpoch = 0;

  /// Mengembalikan kategori lengkap atau fallback dari hasil yang sudah dimuat.
  List<String> get categories =>
      _facets?.categories ??
      (state.reports.map((report) => report.category).toSet().toList()..sort());

  /// Mengembalikan format lengkap atau fallback dari laporan yang terlihat.
  List<LibraryFormatOption> get formats {
    final facets = _facets;
    if (facets != null) return facets.formats;
    final versions =
        state.reports
            .map((report) => report.pipelineVersion)
            .where((version) => version.isNotEmpty)
            .toSet()
            .toList()
          ..sort();
    return versions
        .map(
          (version) => LibraryFormatOption(
            pipelineVersion: version,
            label: reportFormatLabels[version] ?? version,
          ),
        )
        .toList(growable: false);
  }

  Future<void> load({bool forceRefresh = false}) async {
    if (_hasLoaded && !forceRefresh) return;
    _hasLoaded = true;
    final facetsFuture = _loadFacets();
    final cached = await repository.loadCached();
    if (cached.isNotEmpty) {
      state = state.copyWith(
        reports: _sortReports(cached, state.filters.sort),
        syncState: LibrarySyncState.stale,
        message: 'Showing local library data while refreshing.',
      );
      notifyListeners();
    }
    await refresh();
    await facetsFuture;
  }

  /// Memuat opsi filter kategori dan format secara independen dari daftar.
  Future<void> _loadFacets() async {
    try {
      _facets = await repository.loadFacets();
      notifyListeners();
    } on Object {
      _facets = null;
    }
  }

  Future<void> refresh() async {
    final epoch = ++_requestEpoch;
    final result = await repository.fetchPage(filters: state.filters);
    if (epoch != _requestEpoch) return;
    _publishFirstPage(result);
  }

  Future<void> setFilters(LibraryFilters filters) async {
    final epoch = ++_requestEpoch;
    state = state.copyWith(
      filters: filters,
      message: filters.isActive
          ? '${filters.activeLabels.length} filters active; loading results from server...'
          : 'Loading all reports from server...',
      clearRatingReport: true,
    );
    notifyListeners();
    final result = await repository.fetchPage(filters: filters);
    if (epoch != _requestEpoch) return;
    _publishFirstPage(result);
  }

  void setKeyword(String keyword) {
    setFilters(state.filters.withKeyword(keyword));
  }

  Future<void> clearFilters() => setFilters(const LibraryFilters());

  Future<void> loadMore() async {
    final cursor = state.nextCursor;
    if (cursor == null || state.isLoadingMore) return;
    final epoch = _requestEpoch;
    final filters = state.filters;
    state = state.copyWith(
      isLoadingMore: true,
      message: 'Loading the next page...',
    );
    notifyListeners();
    final result = await repository.fetchPage(cursor: cursor, filters: filters);
    if (epoch != _requestEpoch) return;
    if (_keepsLocalCache(result)) {
      state = state.copyWith(isLoadingMore: false, message: result.message);
      notifyListeners();
      return;
    }
    final seen = state.reports.map((report) => report.id).toSet();
    final merged = _sortReports(<LibraryReport>[
      ...state.reports,
      ...result.reports.where((report) => !seen.contains(report.id)),
    ], filters.sort);
    state = state.copyWith(
      reports: merged,
      syncState: merged.isEmpty
          ? LibrarySyncState.empty
          : LibrarySyncState.synced,
      nextCursor: result.nextCursor,
      clearNextCursor: result.nextCursor == null,
      isLoadingMore: false,
      message: '${merged.length} reports loaded.',
    );
    notifyListeners();
  }

  Future<void> rateReport(String reportId, int rating) async {
    if (rating < 1 || rating > 10) {
      _publishMessage('Rating must be between 1 and 10.');
      return;
    }
    state = state.copyWith(
      ratingReportId: reportId,
      message: 'Saving rating...',
    );
    notifyListeners();
    final outcome = await repository.rateReport(
      reportId: reportId,
      rating: rating,
    );
    if (outcome.state == RatingOutcomeState.saved) {
      state = state.copyWith(
        reports: state.reports
            .map(
              (report) => report.id == reportId
                  ? report.copyWith(rating: rating)
                  : report,
            )
            .toList(growable: false),
        clearRatingReport: true,
      );
    }
    _publishMessage(outcome.message);
  }

  Future<void> deleteReport(String reportId) async {
    final outcome = await repository.deleteReport(reportId: reportId);
    if (outcome.state == LibraryDeleteOutcomeState.deleted) {
      state = state.copyWith(
        reports: state.reports
            .where((report) => report.id != reportId)
            .toList(growable: false),
      );
    }
    _publishMessage(outcome.message);
  }

  void _publishFirstPage(LibraryPageResult result) {
    // Kegagalan tanpa payload bersifat non-otoritatif: cache lokal terakhir
    // tetap dipakai dan tidak boleh dihapus oleh hasil transport kosong.
    if (_keepsLocalCache(result)) {
      state = state.copyWith(
        syncState: result.syncState,
        message: result.message,
      );
      notifyListeners();
      return;
    }
    state = state.copyWith(
      reports: _sortReports(result.reports, state.filters.sort),
      syncState: result.syncState,
      nextCursor: result.nextCursor,
      clearNextCursor: result.nextCursor == null,
      isLoadingMore: false,
      message: result.message,
    );
    notifyListeners();
  }

  /// Mengurutkan laporan sesuai pilihan sort tanpa mengubah data sumber.
  List<LibraryReport> _sortReports(
    List<LibraryReport> reports,
    LibrarySortOrder order,
  ) {
    final sorted = List<LibraryReport>.of(reports);
    switch (order) {
      case LibrarySortOrder.newest:
        sorted.sort((a, b) => b.publishedAtUtc.compareTo(a.publishedAtUtc));
      case LibrarySortOrder.oldest:
        sorted.sort((a, b) => a.publishedAtUtc.compareTo(b.publishedAtUtc));
      case LibrarySortOrder.highestRated:
        sorted.sort((a, b) => (b.rating ?? 0).compareTo(a.rating ?? 0));
    }
    return sorted;
  }

  bool _keepsLocalCache(LibraryPageResult result) =>
      result.syncState == LibrarySyncState.failure ||
      (result.syncState == LibrarySyncState.offline && result.reports.isEmpty);

  void _publishMessage(String message) {
    state = state.copyWith(message: message);
    notifyListeners();
  }
}
