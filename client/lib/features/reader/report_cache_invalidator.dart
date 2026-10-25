// Menyatukan invalidasi report antara Library, Reader, dan respons akses ditolak.

import 'reader_offline_store.dart';

/// Menahan tombstone lokal agar respons lama tidak menghidupkan cache terhapus.
class ReportCacheInvalidator {
  /// Mengikat invalidasi pada satu akun dan masa hidup sesi yang sama.
  ReportCacheInvalidator({
    required this.store,
    required this.accountId,
    required this.isActive,
  });

  final ReaderCacheStore store;
  final String? accountId;
  final bool Function() isActive;
  final Set<String> _invalidated = <String>{};

  /// Memeriksa apakah report masih boleh ditampilkan pada scope ini.
  bool allows(String reportId) =>
      isActive() && !_invalidated.contains(reportId);

  /// Menandai report terlebih dahulu sebelum menghapus salinan perangkat.
  Future<void> invalidate(String reportId) async {
    _invalidated.add(reportId);
    final account = accountId;
    if (account != null) {
      await store.delete(accountId: account, reportId: reportId);
    }
  }
}
