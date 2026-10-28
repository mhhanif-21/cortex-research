// Purpose: mengoordinasikan pemuatan laporan cache-first dan mutasi pembaca yang aman.
// Penilaian dan penghapusan adalah perintah repositori yang disuntikkan; ViewModel tidak pernah melakukan panggilan jaringan mentah.

import 'dart:async';

import 'package:flutter/foundation.dart';

import 'reader_models.dart';
import 'reader_preferences.dart';

class ReaderViewModel extends ChangeNotifier {
  ReaderViewModel({
    required this.repository,
    required this.reportId,
    this.preferencesStore,
  }) : state = ReaderViewState(
         theme: preferencesStore?.preferences.theme ?? ReaderTheme.light,
         fontScale: preferencesStore?.preferences.fontScale ?? 1.0,
         fontFamily: preferencesStore?.preferences.fontFamily ?? 'System',
         lineHeight:
             preferencesStore?.preferences.lineHeight ??
             ReaderLineHeight.comfortable,
         contentWidth:
             preferencesStore?.preferences.contentWidth ??
             ReaderContentWidth.standard,
       ) {
    preferencesStore?.addListener(_syncPreferences);
  }

  final ReaderRepository repository;
  final String reportId;
  final ReaderPreferencesStore? preferencesStore;
  ReaderViewState state;
  bool _disposed = false;
  bool ratingSubmitting = false;

  /// Mengabaikan notifikasi dari pemuatan yang selesai setelah layar dibuang.
  @override
  void notifyListeners() {
    if (!_disposed) super.notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    preferencesStore?.removeListener(_syncPreferences);
    super.dispose();
  }

  void _syncPreferences() {
    final preferences = preferencesStore?.preferences;
    if (preferences == null) return;
    state = state.copyWith(
      theme: preferences.theme,
      fontScale: preferences.fontScale,
      fontFamily: preferences.fontFamily,
      lineHeight: preferences.lineHeight,
      contentWidth: preferences.contentWidth,
    );
    notifyListeners();
  }

  /// Mengulang pemuatan report dari state offline atau gagal.
  Future<void> retry() async {
    state = state.copyWith(
      syncState: ReaderSyncState.loading,
      message: '',
      clearReport: true,
    );
    notifyListeners();
    await load();
  }

  Future<void> load() async {
    if (state.syncState != ReaderSyncState.loading) return;
    if (repository case RemoteReaderRepository remoteRepository) {
      final remote = await remoteRepository.loadRemote(reportId);
      if (remote.state == ReaderRemoteLoadState.ready &&
          remote.report != null) {
        state = state.copyWith(
          report: remote.report,
          syncState: ReaderSyncState.ready,
          message: remote.message,
        );
        notifyListeners();
        return;
      }
      // Jaringan gagal: pakai salinan perangkat bila ada agar bacaan tetap jalan.
      final cachedReport = remote.state == ReaderRemoteLoadState.offline
          ? await repository.loadCached(reportId)
          : null;
      if (cachedReport != null) {
        state = state.copyWith(
          report: cachedReport,
          syncState: ReaderSyncState.offline,
          message: 'Report loaded from local cache while offline.',
        );
      } else {
        state = state.copyWith(
          syncState: switch (remote.state) {
            ReaderRemoteLoadState.notFound => ReaderSyncState.notFound,
            ReaderRemoteLoadState.offline => ReaderSyncState.offline,
            _ => ReaderSyncState.failure,
          },
          message: remote.message,
          clearReport: remote.state == ReaderRemoteLoadState.offline,
        );
      }
      notifyListeners();
      return;
    }
    final cachedReport = await repository.loadCached(reportId);
    state = cachedReport != null
        ? state.copyWith(
            report: cachedReport,
            syncState: ReaderSyncState.ready,
            message: 'Report loaded from local cache.',
          )
        : state.copyWith(
            syncState: ReaderSyncState.notFound,
            message: 'Report is not available in this workspace.',
          );
    notifyListeners();
  }

  void setTheme(ReaderTheme theme) {
    state = state.copyWith(theme: theme);
    if (preferencesStore != null) {
      unawaited(preferencesStore!.setTheme(theme));
    }
    notifyListeners();
  }

  void setFontScale(double scale) {
    final bounded = scale.clamp(0.85, 2.0).toDouble();
    state = state.copyWith(fontScale: bounded);
    if (preferencesStore != null) {
      unawaited(preferencesStore!.setFontScale(bounded));
    }
    notifyListeners();
  }

  void setFontFamily(String family) {
    if (!const <String>{'System', 'Serif', 'Sans Serif'}.contains(family)) {
      return;
    }
    state = state.copyWith(fontFamily: family);
    if (preferencesStore != null) {
      unawaited(preferencesStore!.setFontFamily(family));
    }
    notifyListeners();
  }

  void setLineHeight(ReaderLineHeight lineHeight) {
    state = state.copyWith(lineHeight: lineHeight);
    if (preferencesStore != null) {
      unawaited(preferencesStore!.setLineHeight(lineHeight));
    }
    notifyListeners();
  }

  void setContentWidth(ReaderContentWidth contentWidth) {
    state = state.copyWith(contentWidth: contentWidth);
    if (preferencesStore != null) {
      unawaited(preferencesStore!.setContentWidth(contentWidth));
    }
    notifyListeners();
  }

  /// Mengembalikan preferensi tampilan ke default dan menyimpannya.
  Future<void> resetPreferences() async {
    final store = preferencesStore;
    if (store != null) {
      await store.reset();
      return;
    }
    state = state.copyWith(
      theme: ReaderTheme.light,
      fontScale: 1.0,
      fontFamily: 'System',
      lineHeight: ReaderLineHeight.comfortable,
      contentWidth: ReaderContentWidth.standard,
    );
    notifyListeners();
  }

  void toggleEvidence(String evidenceId) {
    final next = state.expandedEvidenceId == evidenceId ? null : evidenceId;
    state = state.copyWith(
      expandedEvidenceId: next,
      clearExpandedEvidence: next == null,
    );
    notifyListeners();
  }

  Future<void> rateReport(int rating) async {
    if (ratingSubmitting || _disposed) return;
    if (rating < 1 || rating > 10 || state.report == null) {
      state = state.copyWith(message: 'Rating must be between 1 and 10.');
      notifyListeners();
      return;
    }
    ratingSubmitting = true;
    notifyListeners();
    ReaderRatingOutcome outcome;
    try {
      outcome = await repository.rateReport(reportId: reportId, rating: rating);
    } on Object {
      outcome = ReaderRatingOutcome.failed();
    } finally {
      ratingSubmitting = false;
    }
    if (_disposed || state.report == null) return;
    if (outcome.state == ReaderRatingState.saved) {
      state = state.copyWith(
        report: state.report!.copyWith(rating: rating),
        message: outcome.message,
      );
    } else {
      state = state.copyWith(message: outcome.message);
    }
    notifyListeners();
  }

  Future<void> deleteReport() async {
    if (state.report == null) return;
    final outcome = await repository.deleteReport(reportId);
    state = state.copyWith(
      syncState: outcome.succeeded ? ReaderSyncState.deleted : state.syncState,
      message: outcome.message,
      clearReport: outcome.succeeded,
    );
    notifyListeners();
  }
}
