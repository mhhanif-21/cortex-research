// Menyediakan port pemulihan paper yang ditolak pengguna.
// Adapter bawaan menyatakan restore belum tersedia tanpa mengubah data.

/// Menetapkan hasil operasi pemulihan paper yang ditolak.
enum RestorePaperState { ready, unavailable, conflict }

/// Menyimpan hasil pemulihan paper beserta pesan statusnya.
class RestorePaperResult {
  /// Membuat hasil restore dengan state dan pesan yang jelas.
  const RestorePaperResult({required this.state, this.message = ''});

  final RestorePaperState state;
  final String message;

  /// Menandakan paper benar-benar dipulihkan backend.
  bool get isRestored => state == RestorePaperState.ready;
}

/// Antarmuka pemulihan paper yang sebelumnya ditolak.
abstract interface class RestorePaperPort {
  /// Memulihkan paper yang ditolak ke daftar aktif.
  Future<RestorePaperResult> restore(String paperId);
}

/// Adapter yang menyatakan restore paper belum tersedia.
class UnavailableRestorePaperPort implements RestorePaperPort {
  /// Membuat adapter dengan pesan status yang jelas.
  const UnavailableRestorePaperPort();

  static const _message = 'Restoring rejected papers is not available yet.';

  /// Mengembalikan state belum tersedia tanpa mengubah data.
  @override
  Future<RestorePaperResult> restore(String paperId) async =>
      const RestorePaperResult(
        state: RestorePaperState.unavailable,
        message: _message,
      );
}
