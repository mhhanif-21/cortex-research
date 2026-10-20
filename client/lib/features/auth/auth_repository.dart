// Menyediakan kontrak operasi autentikasi fitur auth tanpa detail penyedia.
// Hasil hanya memuat status aman; token dan pesan mentah penyedia tidak pernah keluar.

/// Menetapkan status aman hasil operasi akun.
enum AuthResultKind {
  success,
  verificationRequired,
  alreadyRegistered,
  invalidCredentials,
  emailNotVerified,
  rateLimited,
  invalidInput,
  noSession,
  unavailable,
}

/// Membawa status aman operasi akun beserta pesan siap tampil.
class AuthResult {
  /// Membuat hasil dengan status tertentu.
  const AuthResult(this.kind);

  const AuthResult.success() : kind = AuthResultKind.success;
  const AuthResult.verificationRequired()
    : kind = AuthResultKind.verificationRequired;
  const AuthResult.alreadyRegistered()
    : kind = AuthResultKind.alreadyRegistered;
  const AuthResult.invalidCredentials()
    : kind = AuthResultKind.invalidCredentials;
  const AuthResult.emailNotVerified() : kind = AuthResultKind.emailNotVerified;
  const AuthResult.rateLimited() : kind = AuthResultKind.rateLimited;
  const AuthResult.invalidInput() : kind = AuthResultKind.invalidInput;
  const AuthResult.noSession() : kind = AuthResultKind.noSession;
  const AuthResult.unavailable() : kind = AuthResultKind.unavailable;

  final AuthResultKind kind;

  bool get isSuccess => kind == AuthResultKind.success;

  bool get requiresVerification => kind == AuthResultKind.verificationRequired;

  /// Pesan aman berbahasa Indonesia untuk ditampilkan ke pengguna.
  String get safeMessage {
    return switch (kind) {
      AuthResultKind.success => '',
      AuthResultKind.verificationRequired =>
        'Akun dibuat. Konfirmasi email untuk melanjutkan.',
      AuthResultKind.alreadyRegistered =>
        'Email sudah terdaftar. Masuk atau atur ulang kata sandi.',
      AuthResultKind.invalidCredentials => 'Email atau kata sandi tidak valid.',
      AuthResultKind.emailNotVerified =>
        'Email belum diverifikasi. Periksa kotak masuk Anda.',
      AuthResultKind.rateLimited =>
        'Terlalu banyak percobaan. Coba lagi nanti.',
      AuthResultKind.invalidInput => 'Data yang dimasukkan belum valid.',
      AuthResultKind.noSession =>
        'Sesi tidak aktif. Masuk kembali untuk melanjutkan.',
      AuthResultKind.unavailable => 'Layanan belum tersedia. Coba lagi.',
    };
  }
}

/// Batas operasi akun yang dipakai layar auth tanpa menyentuh token langsung.
abstract interface class AuthRepository {
  /// Mendaftarkan akun baru dari email dan kata sandi.
  Future<AuthResult> signUp({required String email, required String password});

  /// Mengirim ulang tautan konfirmasi pendaftaran.
  Future<AuthResult> resendVerification({required String email});

  /// Meminta tautan reset kata sandi.
  Future<AuthResult> requestPasswordReset({required String email});

  /// Mengubah kata sandi sesi aktif tanpa mengakhiri sesi saat gagal.
  Future<AuthResult> changePassword({
    required String currentPassword,
    required String newPassword,
  });
}

/// Adapter gagal-tertutup yang menolak semua operasi akun.
class UnavailableAuthRepository implements AuthRepository {
  /// Membuat adaptor tanpa koneksi penyedia.
  const UnavailableAuthRepository();

  @override
  Future<AuthResult> signUp({
    required String email,
    required String password,
  }) async => const AuthResult.unavailable();

  @override
  Future<AuthResult> resendVerification({required String email}) async =>
      const AuthResult.unavailable();

  @override
  Future<AuthResult> requestPasswordReset({required String email}) async =>
      const AuthResult.unavailable();

  @override
  Future<AuthResult> changePassword({
    required String currentPassword,
    required String newPassword,
  }) async => const AuthResult.unavailable();
}
