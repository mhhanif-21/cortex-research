// Menyediakan port usage, bahasa, dan notifikasi untuk layar Settings.
// Adapter bawaan menyatakan state belum tersedia secara jujur tanpa data dummy.

/// Menetapkan status ketersediaan ringkasan usage akun.
enum UsageSummaryState { ready, unavailable }

/// Menyimpan ringkasan pemakaian dan batas akun yang berasal dari backend.
class UsageSummary {
  /// Membuat ringkasan usage dengan angka nyata dari port.
  const UsageSummary({
    required this.reportsGenerated,
    required this.reportLimit,
    required this.activeSubcategories,
    required this.maxSubcategories,
    required this.customFormats,
    required this.maxFormats,
    required this.resetWindowLabel,
  });

  final int reportsGenerated;
  final int reportLimit;
  final int activeSubcategories;
  final int maxSubcategories;
  final int customFormats;
  final int maxFormats;
  final String resetWindowLabel;

  /// Menandakan kuota laporan hari ini telah habis.
  bool get isReportLimitReached =>
      reportLimit > 0 && reportsGenerated >= reportLimit;

  /// Menghitung sisa laporan yang masih dapat dibuat hari ini.
  int get reportsRemaining {
    if (reportLimit <= 0) return 0;
    return (reportLimit - reportsGenerated).clamp(0, reportLimit);
  }

  /// Mengembalikan rasio pemakaian laporan dalam rentang nol sampai satu.
  double get reportProgress {
    if (reportLimit <= 0) return 0;
    return (reportsGenerated / reportLimit).clamp(0.0, 1.0);
  }
}

/// Menyimpan hasil pemuatan ringkasan usage beserta pesan statusnya.
class UsageSummarySnapshot {
  /// Membuat snapshot usage beserta pesan state yang jelas.
  const UsageSummarySnapshot({
    required this.state,
    this.summary,
    this.message = '',
  });

  final UsageSummaryState state;
  final UsageSummary? summary;
  final String message;
}

/// Antarmuka pengambilan ringkasan usage akun.
abstract interface class UsageSummaryPort {
  /// Memuat ringkasan usage terkini.
  Future<UsageSummarySnapshot> load();
}

/// Adapter yang menyatakan ringkasan usage belum tersedia di backend.
class UnavailableUsageSummaryPort implements UsageSummaryPort {
  /// Membuat adapter dengan pesan status yang jelas.
  const UnavailableUsageSummaryPort();

  static const _message = 'Usage data is not available yet.';

  @override
  Future<UsageSummarySnapshot> load() async => const UsageSummarySnapshot(
    state: UsageSummaryState.unavailable,
    message: _message,
  );
}

/// Menyimpan satu bahasa yang dapat dipilih pengguna.
class LanguageOption {
  /// Membuat opsi bahasa dengan kode, label, dan nama asli.
  const LanguageOption({
    required this.code,
    required this.label,
    required this.nativeLabel,
  });

  final String code;
  final String label;
  final String nativeLabel;
}

/// Menetapkan status ketersediaan preferensi bahasa.
enum LanguagePreferenceState { ready, unavailable }

/// Menyimpan preferensi bahasa akun beserta pilihan yang tersedia.
class LanguagePreferenceSnapshot {
  /// Membuat snapshot bahasa dengan pilihan yang benar-benar berasal dari port.
  const LanguagePreferenceSnapshot({
    required this.state,
    this.currentCode,
    this.options = const <LanguageOption>[],
    this.translateAbstracts = false,
    this.message = '',
  });

  final LanguagePreferenceState state;
  final String? currentCode;
  final List<LanguageOption> options;
  final bool translateAbstracts;
  final String message;
}

/// Antarmuka preferensi bahasa aplikasi.
abstract interface class LanguagePreferencePort {
  /// Memuat preferensi bahasa akun.
  Future<LanguagePreferenceSnapshot> load();

  /// Menyimpan bahasa aplikasi yang dipilih pengguna.
  Future<LanguagePreferenceSnapshot> setLanguage(String code);

  /// Menyimpan preferensi terjemahan abstrak.
  Future<LanguagePreferenceSnapshot> setTranslateAbstracts(bool value);
}

/// Adapter yang menyatakan preferensi bahasa belum tersedia di backend.
class UnavailableLanguagePreferencePort implements LanguagePreferencePort {
  /// Membuat adapter dengan pesan status yang jelas.
  const UnavailableLanguagePreferencePort();

  static const _message = 'Language settings are not available yet.';

  /// Mengembalikan state belum tersedia tanpa menyimpan pilihan apa pun.
  @override
  Future<LanguagePreferenceSnapshot> load() async =>
      const LanguagePreferenceSnapshot(
        state: LanguagePreferenceState.unavailable,
        message: _message,
      );

  @override
  Future<LanguagePreferenceSnapshot> setLanguage(String code) async =>
      const LanguagePreferenceSnapshot(
        state: LanguagePreferenceState.unavailable,
        message: _message,
      );

  @override
  Future<LanguagePreferenceSnapshot> setTranslateAbstracts(bool value) async =>
      const LanguagePreferenceSnapshot(
        state: LanguagePreferenceState.unavailable,
        message: _message,
      );
}
