// Menghubungkan operasi akun fitur auth ke Supabase GoTrue secara nyata.
// Validasi lokal dilakukan sebelum endpoint dipanggil dan sesi tidak diubah saat gagal.

import '../../core/auth/supabase_auth.dart';
import '../../core/auth/password_recovery.dart';
import 'auth_repository.dart';
import 'auth_validation.dart';

/// Implementasi [AuthRepository] di atas sesi Supabase yang sudah ada.
class CoreAuthRepository implements AuthRepository {
  /// Membuat repository dengan manajer sesi Supabase nyata.
  CoreAuthRepository({required SupabaseAuthSessionManager auth, this.recovery})
    : _auth = auth;

  final SupabaseAuthSessionManager _auth;
  final PasswordRecoveryController? recovery;

  @override
  Future<AuthResult> signUp({
    required String email,
    required String password,
  }) async {
    if (validateAuthEmail(email) != null) {
      return const AuthResult.invalidInput();
    }
    if (validateNewPassword(password) != null) {
      return const AuthResult.invalidInput();
    }
    final status = await _auth.signUp(email: email, password: password);
    return AuthResult(_mapStatus(status));
  }

  @override
  Future<AuthResult> resendVerification({required String email}) async {
    if (validateAuthEmail(email) != null) {
      return const AuthResult.invalidInput();
    }
    final status = await _auth.resendConfirmation(email: email);
    return AuthResult(_mapStatus(status));
  }

  @override
  Future<AuthResult> requestPasswordReset({required String email}) async {
    if (validateAuthEmail(email) != null) {
      return const AuthResult.invalidInput();
    }
    final status =
        await (recovery?.request(email) ?? _auth.recoverPassword(email: email));
    return AuthResult(_mapStatus(status));
  }

  @override
  Future<AuthResult> changePassword({
    required String currentPassword,
    required String newPassword,
  }) async {
    if (currentPassword.isEmpty) return const AuthResult.invalidInput();
    if (validateNewPassword(newPassword) != null) {
      return const AuthResult.invalidInput();
    }
    if (newPassword == currentPassword) {
      return const AuthResult.invalidInput();
    }
    final status = await _auth.updatePassword(newPassword: newPassword);
    return AuthResult(_mapStatus(status));
  }

  /// Memetakan status aman manajer sesi ke status hasil fitur auth.
  AuthResultKind _mapStatus(AuthOperationStatus status) {
    return switch (status) {
      AuthOperationStatus.success => AuthResultKind.success,
      AuthOperationStatus.verificationRequired =>
        AuthResultKind.verificationRequired,
      AuthOperationStatus.alreadyRegistered => AuthResultKind.alreadyRegistered,
      AuthOperationStatus.invalidCredentials =>
        AuthResultKind.invalidCredentials,
      AuthOperationStatus.emailNotVerified => AuthResultKind.emailNotVerified,
      AuthOperationStatus.rateLimited => AuthResultKind.rateLimited,
      AuthOperationStatus.invalidInput => AuthResultKind.invalidInput,
      AuthOperationStatus.noSession => AuthResultKind.noSession,
      AuthOperationStatus.unavailable => AuthResultKind.unavailable,
    };
  }
}
