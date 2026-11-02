// Mengikat preferensi akun dan mirror visual startup tanpa memperbesar root aplikasi.
part of 'app.dart';

extension _AppAppearanceBinding on _CortexResearchAppState {
  /// Mengikat preferensi hanya pada identitas Supabase yang benar-benar tersedia.
  void _bindAppearance() {
    _releaseAppearance();
    _appearanceRestored = false;
    final supplied = widget.appearanceStore;
    final accountId = widget.productionRuntime?.auth.userId;
    if (supplied != null) {
      _appearanceStore = supplied;
    } else if (accountId != null && accountId.trim().isNotEmpty) {
      _appearanceStore = AppAppearanceStore(
        repository: FlutterSecureAppAppearanceRepository(),
        accountId: accountId,
      );
      _ownsAppearanceStore = true;
    }
    _appearanceStore?.addListener(_appearanceChanged);
    final store = _appearanceStore;
    if (store != null) unawaited(_restoreAppearance(store));
  }

  /// Menjaga startup tetap tersedia ketika preferensi tampilan perangkat gagal dibaca.
  Future<void> _restoreAppearance(AppAppearanceStore store) async {
    try {
      await store.restore();
    } catch (_) {
      debugPrint('Application appearance preferences could not be restored.');
    }
  }

  /// Melepas listener tanpa membuang controller yang dimiliki pemanggil.
  void _releaseAppearance() {
    _appearanceStore?.removeListener(_appearanceChanged);
    if (_ownsAppearanceStore) _appearanceStore?.dispose();
    _appearanceStore = null;
    _ownsAppearanceStore = false;
  }
}
