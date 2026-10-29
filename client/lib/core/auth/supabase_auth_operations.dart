// Bagian dari supabase_auth.dart: operasi pendaftaran, verifikasi, reset, dan ubah kata sandi.
// Seluruh hasil dikembalikan sebagai status aman tanpa detail penyedia.

part of 'supabase_auth.dart';

/// Menambah operasi akun di atas [SupabaseAuthSessionManager] yang sudah ada.
extension SupabaseAuthOperations on SupabaseAuthSessionManager {
  /// Memuat identitas email dari penyedia terautentikasi untuk sesi lama tanpa metadata email.
  Future<String?> loadAccountEmail() async {
    final current = session;
    if (current == null) return null;
    if (current.email != null) return current.email;
    final generation = accountGeneration;
    try {
      if (!await ensureUsable()) return null;
      final response = await _transport
          .execute(
            CoreHttpRequest(
              method: 'GET',
              path: '/auth/v1/user',
              headers: {
                'apikey': _anonKey,
                'Authorization': 'Bearer $accessToken',
              },
            ),
          )
          .timeout(_requestTimeout);
      if (response.statusCode != 200 || generation != accountGeneration) {
        return null;
      }
      final user = SupabaseAuthSessionManager._objectMap(response.body);
      if (userId == null || user['id'] != userId) return null;
      final email = SupabaseAuthSessionManager._string(user['email']);
      if (email != null && _session != null) {
        await _replace(_session!.copyWith(email: email));
      }
      return email;
    } on Object {
      return null;
    }
  }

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
  Future<AuthOperationStatus> recoverPassword({
    required String email,
    String? codeChallenge,
    Uri? redirectUri,
  }) async {
    try {
      final response = await _transport
          .execute(
            CoreHttpRequest(
              method: 'POST',
              path: redirectUri == null
                  ? '/auth/v1/recover'
                  : '/auth/v1/recover?redirect_to=${Uri.encodeComponent(redirectUri.toString())}',
              headers: <String, String>{
                'apikey': _anonKey,
                'Content-Type': 'application/json',
              },
              body: <String, Object?>{
                'email': email.trim().toLowerCase(),
                if (codeChallenge != null) 'code_challenge': codeChallenge,
                if (codeChallenge != null) 'code_challenge_method': 's256',
              },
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
    return updatePasswordWithToken(token: token, newPassword: newPassword);
  }

  /// Menukar kode PKCE tanpa memberikan akses aplikasi pada sesi recovery.
  Future<AuthSession?> exchangeRecoveryCode(
    String code,
    String verifier,
  ) async {
    try {
      final next = await _authenticate(
        path: '/auth/v1/token?grant_type=pkce',
        body: <String, Object?>{'auth_code': code, 'code_verifier': verifier},
      );
      return next.isUsable && next.userId != null ? next : null;
    } on Object {
      return null;
    }
  }

  /// Mengubah sandi menggunakan bearer sesi eksplisit tanpa mengubah sesi shell.
  Future<AuthOperationStatus> updatePasswordWithToken({
    required String token,
    required String newPassword,
  }) async {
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
