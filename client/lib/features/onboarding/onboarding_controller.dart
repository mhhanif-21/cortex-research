// Purpose: hold the owner login state without exposing credentials, tokens, or
// profile-setup controls to the presentation layer.
// Boundary: a successful Supabase session is usable only after Core confirms
// the owner profile/settings provisioned by F134-T03.

import 'package:flutter/foundation.dart';

enum AuthStatus { signedOut, loading, signedIn, profileNotProvisioned, error }

enum LoginResultKind {
  ready,
  invalidCredentials,
  rateLimited,
  unavailable,
  profileNotProvisioned,
  sessionExpired,
}

/// Safe result returned by the authentication/profile boundary.
///
/// It deliberately contains no provider response, token, or user identity.
class LoginResult {
  const LoginResult(this.kind);

  const LoginResult.ready() : kind = LoginResultKind.ready;
  const LoginResult.invalidCredentials()
    : kind = LoginResultKind.invalidCredentials;
  const LoginResult.rateLimited() : kind = LoginResultKind.rateLimited;
  const LoginResult.unavailable() : kind = LoginResultKind.unavailable;
  const LoginResult.profileNotProvisioned()
    : kind = LoginResultKind.profileNotProvisioned;
  const LoginResult.sessionExpired() : kind = LoginResultKind.sessionExpired;

  final LoginResultKind kind;

  bool get isReady => kind == LoginResultKind.ready;

  String get safeMessage {
    return switch (kind) {
      LoginResultKind.ready => '',
      LoginResultKind.invalidCredentials =>
        'Email atau kata sandi tidak valid.',
      LoginResultKind.rateLimited =>
        'Terlalu banyak percobaan masuk. Coba lagi nanti.',
      LoginResultKind.unavailable =>
        'Layanan masuk atau profil belum tersedia. Coba lagi.',
      LoginResultKind.profileNotProvisioned =>
        'Profil pemilik belum diprovisioning. Hubungi operator aplikasi.',
      LoginResultKind.sessionExpired =>
        'Sesi telah berakhir. Silakan masuk kembali.',
    };
  }
}

/// Production login boundary. Test doubles belong under `client/test/` only.
abstract interface class OnboardingRepository {
  Future<LoginResult> signIn({required String email, required String password});

  Future<LoginResult> restoreSession();
}

/// Fail-closed adapter used only when a non-production test host omits a login
/// repository. It cannot authenticate a user or fabricate a profile.
class UnavailableOnboardingRepository implements OnboardingRepository {
  @override
  Future<LoginResult> signIn({
    required String email,
    required String password,
  }) async => const LoginResult.unavailable();

  @override
  Future<LoginResult> restoreSession() async =>
      const LoginResult.sessionExpired();
}

class OnboardingController extends ChangeNotifier {
  OnboardingController({required this.repository});

  final OnboardingRepository repository;

  AuthStatus authStatus = AuthStatus.signedOut;
  String? authError;

  Future<bool> signIn({required String email, required String password}) async {
    authStatus = AuthStatus.loading;
    authError = null;
    notifyListeners();

    final result = await repository.signIn(email: email, password: password);
    authStatus = switch (result.kind) {
      LoginResultKind.ready => AuthStatus.signedIn,
      LoginResultKind.profileNotProvisioned =>
        AuthStatus.profileNotProvisioned,
      _ => AuthStatus.error,
    };
    authError = result.isReady ? null : result.safeMessage;
    notifyListeners();
    return result.isReady;
  }
}
