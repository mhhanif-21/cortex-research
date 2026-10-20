// Purpose: menahan state login pemilik tanpa mengekspos kredensial, token, atau kontrol penyiapan profil ke lapisan presentasi.
// Sesi Supabase yang sukses hanya dapat dipakai setelah Core mengonfirmasi profil/pengaturan pemilik yang disediakan.

import 'package:flutter/foundation.dart';

enum AuthStatus { signedOut, loading, signedIn, profileNotProvisioned, error }

enum LoginResultKind {
  ready,
  emailVerified,
  invalidCredentials,
  rateLimited,
  unavailable,
  profileNotProvisioned,
  sessionExpired,
  emailNotVerified,
}

/// Safe result returned by the authentication/profile boundary.
///
/// It deliberately contains no provider response, token, or user identity.
class LoginResult {
  const LoginResult(this.kind);

  const LoginResult.ready() : kind = LoginResultKind.ready;
  const LoginResult.emailVerified() : kind = LoginResultKind.emailVerified;
  const LoginResult.invalidCredentials()
    : kind = LoginResultKind.invalidCredentials;
  const LoginResult.rateLimited() : kind = LoginResultKind.rateLimited;
  const LoginResult.unavailable() : kind = LoginResultKind.unavailable;
  const LoginResult.profileNotProvisioned()
    : kind = LoginResultKind.profileNotProvisioned;
  const LoginResult.sessionExpired() : kind = LoginResultKind.sessionExpired;
  const LoginResult.emailNotVerified()
    : kind = LoginResultKind.emailNotVerified;

  final LoginResultKind kind;

  bool get isReady =>
      kind == LoginResultKind.ready || kind == LoginResultKind.emailVerified;

  String get safeMessage {
    return switch (kind) {
      LoginResultKind.ready => '',
      LoginResultKind.emailVerified => '',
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
      LoginResultKind.emailNotVerified =>
        'Email belum diverifikasi. Periksa kotak masuk lalu masuk kembali.',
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
  bool _emailJustVerified = false;

  /// Menandakan email baru saja terkonfirmasi pada percobaan masuk terakhir.
  bool get emailJustVerified => _emailJustVerified;

  Future<bool> signIn({required String email, required String password}) async {
    _emailJustVerified = false;
    authStatus = AuthStatus.loading;
    authError = null;
    notifyListeners();

    final result = await repository.signIn(email: email, password: password);
    _emailJustVerified = result.kind == LoginResultKind.emailVerified;
    authStatus = switch (result.kind) {
      LoginResultKind.ready ||
      LoginResultKind.emailVerified => AuthStatus.signedIn,
      LoginResultKind.profileNotProvisioned => AuthStatus.profileNotProvisioned,
      _ => AuthStatus.error,
    };
    authError = result.isReady ? null : result.safeMessage;
    notifyListeners();
    return result.isReady;
  }

  /// Mengonsumsi penanda email terverifikasi untuk navigasi satu kali.
  bool consumeEmailJustVerified() {
    final value = _emailJustVerified;
    _emailJustVerified = false;
    return value;
  }
}
