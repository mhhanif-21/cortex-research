// Menyediakan port preferensi notifikasi akun untuk Settings dan onboarding.
// Adapter bawaan menyatakan state belum tersedia secara jujur tanpa data dummy.

/// Menetapkan jenis notifikasi yang dapat diatur pengguna.
enum NotificationKind {
  dailyListReady,
  dailyReminder,
  reportReadyOrFailed,
  aiSelectsPapers,
}

/// Menyediakan label tampilan untuk setiap jenis notifikasi.
extension NotificationKindLabel on NotificationKind {
  /// Mengembalikan label yang dapat ditampilkan pada antarmuka.
  String get label => switch (this) {
    NotificationKind.dailyListReady => 'Daily list ready',
    NotificationKind.dailyReminder => 'Daily reminder',
    NotificationKind.reportReadyOrFailed => 'Report ready or failed',
    NotificationKind.aiSelectsPapers => 'When AI selects papers',
  };

  /// Mengembalikan kunci stabil untuk pengujian dan penyimpanan.
  String get keyName => name;
}

/// Menetapkan status ketersediaan preferensi notifikasi.
enum NotificationPreferenceState { ready, unavailable, disabledOnDevice }

/// Menyimpan preferensi notifikasi akun sebagai peta jenis ke boolean.
class NotificationPreferences {
  /// Membuat preferensi dari peta nilai nyata.
  const NotificationPreferences(this.values);

  final Map<NotificationKind, bool> values;

  /// Membaca status aktif satu jenis notifikasi.
  bool isEnabled(NotificationKind kind) => values[kind] ?? false;
}

/// Menyimpan hasil pemuatan preferensi notifikasi beserta pesan statusnya.
class NotificationPreferenceSnapshot {
  /// Membuat snapshot notifikasi beserta pesan state yang jelas.
  const NotificationPreferenceSnapshot({
    required this.state,
    this.preferences,
    this.message = '',
  });

  final NotificationPreferenceState state;
  final NotificationPreferences? preferences;
  final String message;
}

/// Antarmuka preferensi notifikasi akun.
abstract interface class NotificationPreferencePort {
  /// Memuat preferensi notifikasi akun.
  Future<NotificationPreferenceSnapshot> load();

  /// Menyimpan status aktif satu jenis notifikasi.
  Future<NotificationPreferenceSnapshot> setEnabled(
    NotificationKind kind,
    bool enabled,
  );
}

/// Adapter yang menyatakan preferensi notifikasi belum tersedia di backend.
class UnavailableNotificationPreferencePort
    implements NotificationPreferencePort {
  /// Membuat adapter dengan pesan status yang jelas.
  const UnavailableNotificationPreferencePort();

  static const _message = 'Notification settings are not available yet.';

  /// Mengembalikan state belum tersedia tanpa menyimpan perubahan apa pun.
  @override
  Future<NotificationPreferenceSnapshot> load() async =>
      const NotificationPreferenceSnapshot(
        state: NotificationPreferenceState.unavailable,
        message: _message,
      );

  @override
  Future<NotificationPreferenceSnapshot> setEnabled(
    NotificationKind kind,
    bool enabled,
  ) async => const NotificationPreferenceSnapshot(
    state: NotificationPreferenceState.unavailable,
    message: _message,
  );
}
