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

  @override
  void dispose() {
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

  Future<void> load() async {
    if (state.syncState != ReaderSyncState.loading) return;
    final cachedReport = await repository.loadCached(reportId);
    if (cachedReport != null) {
      state = state.copyWith(
        report: cachedReport,
        syncState: ReaderSyncState.ready,
        message: 'Report loaded from local cache.',
      );
    } else if (repository case RemoteReaderRepository remoteRepository) {
      final remote = await remoteRepository.loadRemote(reportId);
      if (remote.state == ReaderRemoteLoadState.ready &&
          remote.report != null) {
        state = state.copyWith(
          report: remote.report,
          syncState: ReaderSyncState.ready,
          message: remote.message,
        );
      } else {
        state = state.copyWith(
          syncState: remote.state == ReaderRemoteLoadState.notFound
              ? ReaderSyncState.notFound
              : ReaderSyncState.failure,
          message: remote.message,
        );
      }
    } else {
      state = state.copyWith(
        syncState: ReaderSyncState.notFound,
        message: 'Report is not available in this workspace.',
      );
    }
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

  void toggleHighlight(String text) {
    final clean = text.trim();
    if (clean.isEmpty) return;
    final updated = Set<String>.from(state.highlights);
    if (updated.contains(clean)) {
      updated.remove(clean);
    } else {
      updated.add(clean);
    }
    state = state.copyWith(highlights: updated);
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
    if (rating < 1 || rating > 10 || state.report == null) {
      state = state.copyWith(message: 'Rating must be between 1 and 10.');
      notifyListeners();
      return;
    }
    final outcome = await repository.rateReport(
      reportId: reportId,
      rating: rating,
    );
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
