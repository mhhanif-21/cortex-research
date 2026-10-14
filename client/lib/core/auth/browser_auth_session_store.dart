// Purpose: menyimpan sesi autentikasi browser selama umur aplikasi aktif.
// Token hanya berada di memori halaman dan tidak ditulis ke penyimpanan web yang dapat dibaca JavaScript.

import 'supabase_auth.dart';

/// Menyediakan penyimpanan sesi privat dalam memori untuk bootstrap browser.
class BrowserAuthSessionStore implements AuthSessionStore {
  AuthSession? _session;

  /// Mengembalikan sesi aktif tanpa memindahkan token ke storage browser.
  @override
  Future<AuthSession?> read() async => _session;

  /// Mengganti sesi aktif untuk refresh dan pemakaian selama halaman hidup.
  @override
  Future<void> write(AuthSession session) async {
    _session = session;
  }

  /// Menghapus sesi aktif ketika logout atau kredensial ditolak.
  @override
  Future<void> clear() async {
    _session = null;
  }
}
