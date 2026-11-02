// Mengikat state shell dan navigasi pada batas sesi produksi yang aktif.
part of 'app.dart';

extension _AppSessionBinding on _CortexResearchAppState {
  /// Membentuk preferensi dan lencana baru hanya ketika identitas sesi berubah.
  void _bindAccountState({bool replace = false}) {
    if (replace) {
      _fallbackAppearance = const AppAppearancePreferences();
      unawaited(_startupAppearance.clear());
      _readerPreferences.dispose();
      _notificationBadge?.dispose();
      _notificationBadge = null;
    }
    _boundGeneration = widget.productionRuntime?.auth.accountGeneration;
    _readerPreferences = ReaderPreferencesStore(
      repository:
          widget.productionRuntime?.readerPreferencesRepository ??
          UnavailableReaderPreferencesRepository(),
    );
    if (widget.productionRuntime?.auth.isSignedIn == true) {
      unawaited(_readerPreferences.restore());
    }
    _bindAppearance();
  }

  /// Membuka form reset hanya setelah callback tervalidasi oleh verifier lokal.
  Future<void> _handleRecoveryLink(Uri uri) async {
    final runtime = widget.productionRuntime;
    if (runtime == null) return;
    final generation = runtime.auth.accountGeneration;
    final accepted = await runtime.recovery.accept(uri);
    if (_navigatorKey.currentState == null) {
      await WidgetsBinding.instance.endOfFrame;
    }
    if (!mounted ||
        widget.productionRuntime != runtime ||
        runtime.auth.accountGeneration != generation) {
      return;
    }
    _navigatorKey.currentState?.pushAndRemoveUntil(
      MaterialPageRoute<void>(
        builder: (_) => RecoveryPasswordScreen(
          controller: runtime.recovery,
          accepted: accepted,
          onSignIn: () async {
            await runtime.recovery.cancel();
            if (runtime.auth.accountGeneration == generation) {
              await runtime.auth.rejectSession();
            }
          },
        ),
      ),
      (_) => false,
    );
  }
}
