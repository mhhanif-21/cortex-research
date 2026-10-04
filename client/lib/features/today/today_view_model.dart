// Purpose: orchestrate cache-first Today loading and explicit sync states.
// Security boundary: only typed repository outcomes reach the UI; transport
// errors and raw response bodies are never exposed.

import 'package:flutter/foundation.dart';

import 'today_models.dart';
import 'today_repository.dart';

class TodayViewModel extends ChangeNotifier {
  TodayViewModel({required this.repository});

  final TodayRepository repository;
  TodayViewState state = const TodayViewState();
  bool _hasLoaded = false;

  Future<void> load({String? targetDate}) async {
    if (_hasLoaded && targetDate == null) return;
    _hasLoaded = true;
    final cached = await repository.loadCached();
    if (cached.isNotEmpty && targetDate == null) {
      state = state.copyWith(
        papers: cached,
        syncState: SyncState.stale,
        message: 'Data lokal ditampilkan. Memeriksa pembaruan...',
      );
      notifyListeners();
    } else {
      state = state.copyWith(syncState: SyncState.loading, message: 'Memuat daftar paper...');
      notifyListeners();
    }
    await refresh(targetDate: targetDate);
  }

  Future<void> refresh({String? targetDate}) async {
    state = state.copyWith(
      syncState: state.papers.isEmpty ? SyncState.loading : state.syncState,
      isRefreshing: true,
    );
    notifyListeners();
    final result = await repository.refresh(targetDate: targetDate);
    if (result.isSuccess && result.value != null) {
      final papers = result.value!.papers;
      state = state.copyWith(
        papers: papers,
        syncState: papers.isEmpty ? SyncState.empty : SyncState.synced,
        message: papers.isEmpty ? 'Belum ada paper untuk hari ini.' : 'Sinkronisasi selesai.',
        isRefreshing: false,
      );
      notifyListeners();
      return;
    }

    final hasCache = state.papers.isNotEmpty;
    state = state.copyWith(
      syncState: hasCache ? SyncState.offline : SyncState.failure,
      message: hasCache
          ? 'Offline atau server belum tersedia. Menampilkan data lokal.'
          : 'Daftar paper belum dapat dimuat. Coba lagi.',
      isRefreshing: false,
    );
    notifyListeners();
  }

  String statusLabel(PaperStatus status) {
    switch (status) {
      case PaperStatus.newPaper:
        return 'Belum ditriase';
      case PaperStatus.accepted:
        return 'Diterima';
      case PaperStatus.deferred:
        return 'Ditunda';
      case PaperStatus.rejected:
        return 'Ditolak';
      case PaperStatus.processing:
        return 'Sedang diproses';
    }
  }
}
