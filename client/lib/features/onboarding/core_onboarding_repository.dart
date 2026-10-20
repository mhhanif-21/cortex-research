// Purpose: menghubungkan login pemilik ke Supabase Auth dan gerbang profil.
// Klien hanya memverifikasi profil yang telah disediakan melalui Core; tidak pernah membuat goal, kategori, topik, keanggotaan, atau pengaturan saat login.

import '../../core/api/api_models.dart';
import '../../core/api/core_api_client.dart';
import '../../core/auth/supabase_auth.dart';
import '../settings/core_settings_repository.dart';
import 'onboarding_controller.dart';

class CoreOnboardingRepository implements OnboardingRepository {
  CoreOnboardingRepository({
    required SupabaseAuthSessionManager auth,
    required CoreApiClient client,
    required SettingsRequestMetadataFactory metadataFactory,
  }) : _auth = auth,
       _settings = CoreSettingsRepository(
         client: client,
         metadataFactory: metadataFactory,
       );

  final SupabaseAuthSessionManager _auth;
  final CoreSettingsRepository _settings;

  @override
  Future<LoginResult> signIn({
    required String email,
    required String password,
  }) async {
    final authenticated = await _auth.signIn(email: email, password: password);
    if (!authenticated) return _authFailureResult();
    final ready = await _verifyProvisionedProfile();
    // Email yang sebelumnya menunggu verifikasi dan kini berhasil masuk
    // diarahkan ke layar konfirmasi sekali saja.
    if (ready.isReady && _auth.consumePendingVerification(email)) {
      return const LoginResult.emailVerified();
    }
    return ready;
  }

  @override
  Future<LoginResult> restoreSession() async {
    if (!await _auth.ensureUsable()) {
      return const LoginResult.sessionExpired();
    }
    return _verifyProvisionedProfile();
  }

  Future<LoginResult> _verifyProvisionedProfile() async {
    try {
      await _settings.verifyProvisionedProfile();
      return const LoginResult.ready();
    } on SettingsSyncFailure catch (failure) {
      if (failure.kind == ApiErrorKind.unauthorized) {
        return _expiredSessionResult();
      }
      if (failure.kind == ApiErrorKind.forbidden ||
          failure.kind == ApiErrorKind.notFound) {
        return const LoginResult.profileNotProvisioned();
      }
      return const LoginResult.unavailable();
    } on Object {
      // Unexpected transport/adapter failures are kept fail-closed and never
      // expose a raw Core response to the login screen.
      return const LoginResult.unavailable();
    }
  }

  Future<LoginResult> _expiredSessionResult() async {
    await _auth.signOut();
    return const LoginResult.sessionExpired();
  }

  LoginResult _authFailureResult() {
    return switch (_auth.lastSignInFailure) {
      AuthSignInFailure.invalidCredentials =>
        const LoginResult.invalidCredentials(),
      AuthSignInFailure.rateLimited => const LoginResult.rateLimited(),
      AuthSignInFailure.emailNotVerified =>
        const LoginResult.emailNotVerified(),
      _ => const LoginResult.unavailable(),
    };
  }
}
