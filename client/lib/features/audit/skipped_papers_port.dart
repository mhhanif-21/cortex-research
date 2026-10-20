// Menyediakan port daftar paper yang di-skip AI beserta alasan dan konteksnya.
// Adapter bawaan menyatakan data belum tersedia tanpa mengarang daftar paper.

/// Menetapkan status pemuatan daftar paper yang di-skip AI.
enum SkippedPapersState { ready, unavailable }

/// Menyimpan satu paper yang di-skip AI beserta alasan dan konteks daftar.
class SkippedPaper {
  /// Membuat paper skipped dengan metadata nyata dan alasan opsional.
  const SkippedPaper({
    required this.paperId,
    required this.title,
    this.authors = const <String>[],
    this.arxivId,
    this.category,
    this.reason,
    this.abstractText,
    this.dailyListDate,
    this.selectedCount,
    this.formatLabel,
  });

  final String paperId;
  final String title;
  final List<String> authors;
  final String? arxivId;
  final String? category;
  final String? reason;
  final String? abstractText;
  final DateTime? dailyListDate;
  final int? selectedCount;
  final String? formatLabel;
}

/// Menyimpan kelompok paper skipped pada satu tanggal daftar harian.
class SkippedDailyGroup {
  /// Membuat kelompok harian dengan tanggal dan daftar paper-nya.
  const SkippedDailyGroup({required this.localDate, required this.papers});

  final DateTime localDate;
  final List<SkippedPaper> papers;
}

/// Menyimpan hasil pemuatan daftar paper skipped beserta pesan statusnya.
class SkippedPapersSnapshot {
  /// Membuat snapshot daftar skipped dengan state dan pesannya.
  const SkippedPapersSnapshot({
    required this.state,
    this.groups = const <SkippedDailyGroup>[],
    this.totalCount = 0,
    this.message = '',
  });

  final SkippedPapersState state;
  final List<SkippedDailyGroup> groups;
  final int totalCount;
  final String message;

  /// Menandakan daftar benar-benar tersedia dari backend.
  bool get isReady => state == SkippedPapersState.ready;

  /// Mencari satu paper skipped berdasarkan id di seluruh kelompok.
  SkippedPaper? findPaper(String paperId) {
    for (final group in groups) {
      for (final paper in group.papers) {
        if (paper.paperId == paperId) return paper;
      }
    }
    return null;
  }
}

/// Antarmuka pemuatan daftar paper yang di-skip AI.
abstract interface class SkippedPapersPort {
  /// Memuat daftar paper skipped yang dikelompokkan per daftar harian.
  Future<SkippedPapersSnapshot> loadSkipped();
}

/// Adapter yang menyatakan daftar paper skipped belum tersedia.
class UnavailableSkippedPapersPort implements SkippedPapersPort {
  /// Membuat adapter dengan pesan status yang jelas.
  const UnavailableSkippedPapersPort();

  static const _message = 'Skipped paper history is not available yet.';

  /// Mengembalikan state belum tersedia tanpa mengarang daftar paper.
  @override
  Future<SkippedPapersSnapshot> loadSkipped() async =>
      const SkippedPapersSnapshot(
        state: SkippedPapersState.unavailable,
        message: _message,
      );
}
