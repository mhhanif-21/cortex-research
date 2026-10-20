// Menyediakan port data akun untuk export data dan hapus akun pengguna.
// Adapter bawaan menyatakan state belum tersedia tanpa aksi destruktif palsu.

/// Menetapkan status hasil operasi data akun.
enum AccountDataState { ready, unavailable }

/// Menyimpan hasil operasi data akun beserta tautan dan pesannya.
class AccountDataSnapshot {
  /// Membuat snapshot data akun dengan state dan pesan yang jelas.
  const AccountDataSnapshot({
    required this.state,
    this.exportUrl,
    this.message = '',
  });

  final AccountDataState state;
  final Uri? exportUrl;
  final String message;

  /// Menandakan operasi benar-benar didukung backend.
  bool get isReady => state == AccountDataState.ready;
}

/// Antarmuka permintaan export data dan penghapusan akun.
abstract interface class AccountDataPort {
  /// Meminta tautan export data pengguna.
  Future<AccountDataSnapshot> requestExport();

  /// Menghapus akun pengguna dengan konfirmasi eksplisit.
  Future<AccountDataSnapshot> deleteAccount({required String confirmation});
}

/// Adapter yang menyatakan operasi data akun belum tersedia.
class UnavailableAccountDataPort implements AccountDataPort {
  /// Membuat adapter dengan pesan status yang jelas.
  const UnavailableAccountDataPort();

  static const _message = 'Account data actions are not available yet.';

  /// Mengembalikan state belum tersedia tanpa mengklaim export dibuat.
  @override
  Future<AccountDataSnapshot> requestExport() async =>
      const AccountDataSnapshot(
        state: AccountDataState.unavailable,
        message: _message,
      );

  /// Mengembalikan state belum tersedia tanpa menghapus akun.
  @override
  Future<AccountDataSnapshot> deleteAccount({
    required String confirmation,
  }) async => const AccountDataSnapshot(
    state: AccountDataState.unavailable,
    message: _message,
  );
}
