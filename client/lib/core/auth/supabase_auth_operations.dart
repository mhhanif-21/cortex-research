// Bagian dari supabase_auth.dart: operasi pendaftaran, verifikasi, reset, dan ubah kata sandi.
// Seluruh hasil dikembalikan sebagai status aman tanpa detail penyedia.

part of 'supabase_auth.dart';

/// Menambah operasi akun di atas [SupabaseAuthSessionManager] yang sudah ada.
extension SupabaseAuthOperations on SupabaseAuthSessionManager {
  /// Mengingat email yang menunggu verifikasi agar dapat dikenali saat masuk.
  void rememberPendingVerification(String email) {
    final normalized = email.trim().toLowerCase();
    if (normalized.isEmpty) return;
    _pendingVerificationEmail = normalized;
  }

  /// Mengonsumsi penanda verifikasi email dan benar bila email cocok.
  bool consumePendingVerification(String email) {
    final normalized = email.trim().toLowerCase();
    if (normalized.isEmpty || _pendingVerificationEmail != normalized) {
      return false;
    }
    _pendingVerificationEmail = null;
    return true;
  }

  /// Mendaftarkan akun baru; benar bila penyedia langsung membuat sesi.
  Future<AuthOperationStatus> signUp({
    required String email,
    required String password,
  }) async {
    final normalizedEmail = email.trim().toLowerCase();
    try {
      final response = await _transport
          .execute(
            CoreHttpRequest(
              method: 'POST',
              path: '/auth/v1/signup',
              headers: <String, String>{
                'apikey': _anonKey,
                'Content-Type': 'application/json',
              },
              body: <String, Object?>{
                'email': normalizedEmail,
                'password': password,
              },
            ),
          )
          .timeout(_requestTimeout);
      final status = response.statusCode;
      if (status >= 200 && status < 300) {
        if (SupabaseAuthSessionManager._string(
              SupabaseAuthSessionManager._tryObjectMap(
                response.body,
              )?['access_token'],
            ) !=
            null) {
          await _replace(_sessionFromPayload(response.body));
          return AuthOperationStatus.success;
        }
        // Penyedia mengembalikan user tanpa sesi: akun baru menunggu konfirmasi,
        // sedangkan akun yang sudah ada disamarkan dengan daftar identitas kosong.
        final user = SupabaseAuthSessionManager._tryObjectMap(
          response.body,
        )?['user'];
        final identities = user is Map ? user['identities'] : null;
        if (identities is List && identities.isEmpty) {
          return AuthOperationStatus.alreadyRegistered;
        }
        rememberPendingVerification(normalizedEmail);
        return AuthOperationStatus.verificationRequired;
      }
      if (status == 429) return AuthOperationStatus.rateLimited;
      if (status >= 500) return AuthOperationStatus.unavailable;
      final errorCode = SupabaseAuthSessionManager._errorCodeFromBody(
        response.body,
      );
      if (errorCode != null &&
          (errorCode.contains('already') || errorCode.contains('exists'))) {
        return AuthOperationStatus.alreadyRegistered;
      }
      return AuthOperationStatus.invalidInput;
    } on Object {
      return AuthOperationStatus.unavailable;
    }
  }

  /// Mengirim ulang tautan konfirmasi pendaftaran melalui endpoint resend.
  Future<AuthOperationStatus> resendConfirmation({
    required String email,
  }) async {
    try {
      final response = await _transport
          .execute(
            CoreHttpRequest(
              method: 'POST',
              path: '/auth/v1/resend',
              headers: <String, String>{
                'apikey': _anonKey,
                'Content-Type': 'application/json',
              },
              body: <String, Object?>{
                'type': 'signup',
                'email': email.trim().toLowerCase(),
              },
            ),
          )
          .timeout(_requestTimeout);
      return _actionStatus(response.statusCode);
    } on Object {
      return AuthOperationStatus.unavailable;
    }
  }

  /// Meminta tautan reset kata sandi melalui endpoint recover.
  Future<AuthOperationStatus> recoverPassword({required String email}) async {
    try {
      final response = await _transport
          .execute(
            CoreHttpRequest(
              method: 'POST',
              path: '/auth/v1/recover',
              headers: <String, String>{
                'apikey': _anonKey,
                'Content-Type': 'application/json',
              },
              body: <String, Object?>{'email': email.trim().toLowerCase()},
            ),
          )
          .timeout(_requestTimeout);
      return _actionStatus(response.statusCode);
    } on Object {
      return AuthOperationStatus.unavailable;
    }
  }

  /// Mengubah kata sandi sesi aktif tanpa mengakhiri sesi saat gagal.
  Future<AuthOperationStatus> updatePassword({
    required String newPassword,
  }) async {
    final token = accessToken;
    if (token == null) return AuthOperationStatus.noSession;
    try {
      final response = await _transport
          .execute(
            CoreHttpRequest(
              method: 'PUT',
              path: '/auth/v1/user',
              headers: <String, String>{
                'apikey': _anonKey,
                'Authorization': 'Bearer $token',
                'Content-Type': 'application/json',
              },
              body: <String, Object?>{'password': newPassword},
            ),
          )
          .timeout(_requestTimeout);
      final status = response.statusCode;
      if (status >= 200 && status < 300) return AuthOperationStatus.success;
      if (status == 429) return AuthOperationStatus.rateLimited;
      if (status == 401) return AuthOperationStatus.noSession;
      if (status >= 500) return AuthOperationStatus.unavailable;
      return AuthOperationStatus.invalidInput;
    } on Object {
      // Kegagalan ubah sandi tidak menghapus sesi yang sedang aktif.
      return AuthOperationStatus.unavailable;
    }
  }
}

/// Memetakan status HTTP operasi non-sesi ke status aman.
AuthOperationStatus _actionStatus(int statusCode) {
  if (statusCode >= 200 && statusCode < 300) {
    return AuthOperationStatus.success;
  }
  if (statusCode == 429) return AuthOperationStatus.rateLimited;
  if (statusCode == 400 || statusCode == 422) {
    return AuthOperationStatus.invalidInput;
  }
  return AuthOperationStatus.unavailable;
}
