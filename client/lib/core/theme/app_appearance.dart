// Mengelola preferensi tampilan aplikasi secara terpisah dari preferensi Reader.
// Nilai katalog stabil memungkinkan preferensi dipulihkan lintas versi aplikasi.

import 'package:flutter/foundation.dart';

/// Menetapkan font sistem yang tersedia tanpa unduhan jaringan.
enum AppFontFamily { systemSans, systemSerif, systemMonospace }

/// Menetapkan mode warna aplikasi yang didukung.
enum AppThemeMode { light, dark }

/// Menetapkan keluarga tema warna aplikasi yang dapat dipilih pengguna.
enum AppColorTheme { cortex, parchment, indigo }

/// Menetapkan tingkat ukuran teks global yang tersedia.
enum AppFontSize { small, medium, large }

/// Menyediakan nilai skala dan label ukuran teks.
extension AppFontSizeValue on AppFontSize {
  /// Mengembalikan skala teks untuk tipografi aplikasi.
  double get scale => switch (this) {
    AppFontSize.small => 0.9,
    AppFontSize.medium => 1,
    AppFontSize.large => 1.1,
  };

  /// Mengembalikan label ukuran yang dapat ditampilkan.
  String get label => switch (this) {
    AppFontSize.small => 'Small',
    AppFontSize.medium => 'Medium',
    AppFontSize.large => 'Large',
  };
}

/// Menyediakan nilai penyimpanan, font Flutter, dan label setiap font.
extension AppFontFamilyValue on AppFontFamily {
  /// Mengembalikan nilai stabil yang disimpan pada perangkat.
  String get storageValue => switch (this) {
    AppFontFamily.systemSans => 'system_sans',
    AppFontFamily.systemSerif => 'system_serif',
    AppFontFamily.systemMonospace => 'system_monospace',
  };

  /// Mengembalikan nama font platform atau null untuk font bawaan.
  String? get flutterFamily => switch (this) {
    AppFontFamily.systemSans => null,
    AppFontFamily.systemSerif => 'serif',
    AppFontFamily.systemMonospace => 'monospace',
  };

  /// Mengembalikan label font yang dapat ditampilkan pada antarmuka.
  String get label => switch (this) {
    AppFontFamily.systemSans => 'System Sans',
    AppFontFamily.systemSerif => 'System Serif',
    AppFontFamily.systemMonospace => 'System Monospace',
  };
}

/// Menyediakan representasi stabil untuk mode tampilan aplikasi.
extension AppThemeModeValue on AppThemeMode {
  /// Mengembalikan nilai mode yang disimpan pada perangkat.
  String get storageValue => name;
}

/// Menyediakan nilai penyimpanan dan label setiap keluarga tema warna.
extension AppColorThemeValue on AppColorTheme {
  /// Mengembalikan nilai stabil yang disimpan pada perangkat.
  String get storageValue => name;

  /// Mengembalikan label tema yang dapat ditampilkan pada antarmuka.
  String get label => switch (this) {
    AppColorTheme.cortex => 'Cortex',
    AppColorTheme.parchment => 'Parchment',
    AppColorTheme.indigo => 'Indigo',
  };
}

/// Menyimpan pilihan tema dan font aplikasi dalam satu nilai immutable.
class AppAppearancePreferences {
  /// Membuat preferensi dengan nilai awal yang tidak bergantung pada Reader.
  const AppAppearancePreferences({
    this.themeMode = AppThemeMode.dark,
    this.colorTheme = AppColorTheme.cortex,
    this.fontFamily = AppFontFamily.systemSans,
    this.fontSize = AppFontSize.medium,
  });

  final AppThemeMode themeMode;
  final AppColorTheme colorTheme;
  final AppFontFamily fontFamily;
  final AppFontSize fontSize;

  /// Membuat salinan dengan perubahan parsial yang diberikan.
  AppAppearancePreferences copyWith({
    AppThemeMode? themeMode,
    AppColorTheme? colorTheme,
    AppFontFamily? fontFamily,
    AppFontSize? fontSize,
  }) => AppAppearancePreferences(
    themeMode: themeMode ?? this.themeMode,
    colorTheme: colorTheme ?? this.colorTheme,
    fontFamily: fontFamily ?? this.fontFamily,
    fontSize: fontSize ?? this.fontSize,
  );

  /// Membandingkan nilai tema, warna, dan font.
  @override
  bool operator ==(Object other) =>
      other is AppAppearancePreferences &&
      other.themeMode == themeMode &&
      other.colorTheme == colorTheme &&
      other.fontFamily == fontFamily &&
      other.fontSize == fontSize;

  /// Menghasilkan hash yang konsisten dengan kesetaraan nilai.
  @override
  int get hashCode => Object.hash(themeMode, colorTheme, fontFamily, fontSize);
}

/// Menyediakan penyimpanan preferensi yang dibatasi oleh akun.
abstract interface class AppAppearanceRepository {
  /// Membaca preferensi milik akun yang diberikan.
  Future<AppAppearancePreferences> load(String accountId);

  /// Menyimpan preferensi tanpa mengubah namespace Reader.
  Future<void> save(String accountId, AppAppearancePreferences preferences);
}

/// Mengelola pemulihan dan penulisan preferensi tampilan akun aktif.
class AppAppearanceStore extends ChangeNotifier {
  /// Membuat controller untuk satu identitas akun.
  AppAppearanceStore({
    required AppAppearanceRepository repository,
    required String accountId,
    AppAppearancePreferences initial = const AppAppearancePreferences(),
  }) : _repository = repository,
       _accountId = _validateAccountId(accountId),
       _preferences = initial,
       _requestedPreferences = initial;

  final AppAppearanceRepository _repository;
  final String _accountId;
  AppAppearancePreferences _preferences;
  AppAppearancePreferences _requestedPreferences;
  Future<void> _pendingWrite = Future<void>.value();
  bool _disposed = false;

  /// Mengembalikan preferensi terakhir yang berhasil disimpan atau dipulihkan.
  AppAppearancePreferences get preferences => _preferences;

  /// Memulihkan preferensi akun dan menerbitkan perubahan ke listener.
  Future<void> restore() async {
    final restored = await _repository.load(_accountId);
    _preferences = restored;
    _requestedPreferences = restored;
    if (!_disposed) notifyListeners();
  }

  /// Menyimpan perubahan mode warna secara berurutan.
  Future<void> setThemeMode(AppThemeMode themeMode) =>
      _update(_requestedPreferences.copyWith(themeMode: themeMode));

  /// Menyimpan perubahan keluarga tema warna secara berurutan.
  Future<void> setColorTheme(AppColorTheme colorTheme) =>
      _update(_requestedPreferences.copyWith(colorTheme: colorTheme));

  /// Menyimpan perubahan font secara berurutan.
  Future<void> setFontFamily(AppFontFamily fontFamily) =>
      _update(_requestedPreferences.copyWith(fontFamily: fontFamily));

  /// Menyimpan perubahan ukuran teks global secara berurutan.
  Future<void> setFontSize(AppFontSize fontSize) =>
      _update(_requestedPreferences.copyWith(fontSize: fontSize));

  /// Mengantrikan perubahan agar penulisan cepat tidak saling menimpa.
  Future<void> _update(AppAppearancePreferences next) {
    final write = _pendingWrite.then((_) async {
      await _repository.save(_accountId, next);
      _preferences = next;
      if (!_disposed) notifyListeners();
    });
    _requestedPreferences = next;
    _pendingWrite = write.catchError((Object _) {});
    return write;
  }

  /// Menolak identitas akun kosong agar data tidak berbagi namespace.
  static String _validateAccountId(String value) {
    if (value.trim().isEmpty) {
      throw ArgumentError.value(value, 'accountId', 'must not be empty');
    }
    return value.trim();
  }

  /// Menutup controller dan menghentikan notifikasi berikutnya.
  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
