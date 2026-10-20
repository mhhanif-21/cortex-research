// Menyediakan port export PDF untuk opsi, progres, hasil, dan kegagalan job.
// Adapter bawaan menyatakan export belum tersedia tanpa membuat file palsu.

/// Menetapkan tampilan PDF yang dipilih pengguna.
enum ExportAppearance { cleanWhite, matchTheme }

/// Menetapkan ukuran halaman PDF yang dipilih pengguna.
enum ExportPageSize { a4, letter }

/// Menyimpan opsi export PDF yang dikirim ke backend.
class ExportOptions {
  /// Membuat opsi export dengan format laporan dan preferensi tampilan.
  const ExportOptions({
    required this.pipelineVersion,
    required this.appearance,
    required this.pageSize,
    required this.includeHighlights,
    this.includeFigures = true,
  });

  final String pipelineVersion;
  final ExportAppearance appearance;
  final ExportPageSize pageSize;
  final bool includeHighlights;
  final bool includeFigures;
}

/// Menetapkan keadaan job export PDF pada siklus permintaan.
enum ExportJobState { unavailable, queued, running, ready, failed }

/// Menyimpan snapshot job export beserta progres dan hasilnya.
class ExportJobSnapshot {
  /// Membuat snapshot job dengan state, progres, dan hasil yang nyata.
  const ExportJobSnapshot({
    required this.state,
    this.jobId,
    this.progress,
    this.fileName,
    this.pageCount,
    this.downloadUrl,
    this.message = '',
  });

  final ExportJobState state;
  final String? jobId;
  final double? progress;
  final String? fileName;
  final int? pageCount;
  final Uri? downloadUrl;
  final String message;

  /// Menandakan job benar-benar selesai dan menghasilkan berkas.
  bool get isReady => state == ExportJobState.ready && downloadUrl != null;

  /// Menandakan export belum didukung backend.
  bool get isUnavailable => state == ExportJobState.unavailable;

  /// Menandakan job masih berjalan dan dapat dipantau ulang.
  bool get isRunning =>
      state == ExportJobState.queued || state == ExportJobState.running;
}

/// Antarmuka permintaan dan pemantauan job export PDF.
abstract interface class ExportPort {
  /// Meminta job export PDF untuk laporan yang dipilih.
  Future<ExportJobSnapshot> requestExport({
    required String reportId,
    required ExportOptions options,
  });

  /// Memuat status job export yang sedang berjalan atau selesai.
  Future<ExportJobSnapshot> loadStatus({required String jobId});
}

/// Adapter yang menyatakan export PDF belum tersedia.
class UnavailableExportPort implements ExportPort {
  /// Membuat adapter dengan pesan status yang jelas.
  const UnavailableExportPort();

  static const _message = 'PDF export is not available yet.';

  /// Mengembalikan state belum tersedia tanpa membuat berkas.
  @override
  Future<ExportJobSnapshot> requestExport({
    required String reportId,
    required ExportOptions options,
  }) async => const ExportJobSnapshot(
    state: ExportJobState.unavailable,
    message: _message,
  );

  /// Mengembalikan state belum tersedia tanpa hasil job.
  @override
  Future<ExportJobSnapshot> loadStatus({required String jobId}) async =>
      const ExportJobSnapshot(
        state: ExportJobState.unavailable,
        message: _message,
      );
}
