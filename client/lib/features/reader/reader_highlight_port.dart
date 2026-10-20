// Menyediakan port highlight pembaca beserta adapter yang menyatakan belum tersedia.
// Highlight durable bergantung endpoint backend; tanpa itu tidak ada klaim tersimpan.

/// Menetapkan status hasil aksi highlight pembaca.
enum ReaderHighlightState { saved, unavailable }

/// Menyimpan hasil aksi highlight beserta pesan statusnya.
class ReaderHighlightResult {
  /// Membuat hasil dengan state dan pesan yang jelas.
  const ReaderHighlightResult({required this.state, this.message = ''});

  final ReaderHighlightState state;
  final String message;

  /// Menandakan highlight benar-benar tersimpan.
  bool get isSaved => state == ReaderHighlightState.saved;
}

/// Menetapkan permintaan penyimpanan satu kutipan yang disorot.
class ReaderHighlightRequest {
  /// Membuat permintaan highlight dengan report, teks, dan bukti opsional.
  const ReaderHighlightRequest({
    required this.reportId,
    required this.text,
    this.evidenceId,
  });

  final String reportId;
  final String text;
  final String? evidenceId;
}

/// Antarmuka penyimpanan highlight pembaca.
abstract interface class ReaderHighlightPort {
  /// Menyimpan kutipan yang disorot pengguna.
  Future<ReaderHighlightResult> save(ReaderHighlightRequest request);
}

/// Adapter yang menyatakan highlight belum tersedia tanpa mengubah data.
class UnavailableReaderHighlightPort implements ReaderHighlightPort {
  /// Membuat adapter dengan pesan status yang jelas.
  const UnavailableReaderHighlightPort();

  static const _message = 'Highlights are not available yet.';

  /// Mengembalikan state belum tersedia tanpa mengklaim tersimpan.
  @override
  Future<ReaderHighlightResult> save(ReaderHighlightRequest request) async =>
      const ReaderHighlightResult(
        state: ReaderHighlightState.unavailable,
        message: _message,
      );
}
