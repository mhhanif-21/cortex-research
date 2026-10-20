// Menyimpan preferensi tampilan per akun melalui penyimpanan aman platform.
// Kunci akun dan JSON divalidasi agar data rusak tidak menimpa preferensi valid.

import 'dart:convert';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import 'app_appearance.dart';

/// Menandai nilai tersimpan yang tidak sesuai dengan kontrak appearance.
class AppAppearanceFormatException extends FormatException {
  /// Membuat galat untuk isi preferensi yang tidak didukung.
  AppAppearanceFormatException(super.message);
}

/// Menyediakan akses key-value untuk adapter penyimpanan preferensi.
abstract interface class AppAppearanceKeyValueStore {
  /// Membaca nilai untuk kunci yang diberikan.
  Future<String?> read(String key);

  /// Menulis nilai secara durable untuk kunci yang diberikan.
  Future<void> write(String key, String value);
}

/// Menghubungkan repository preferensi dengan secure storage platform.
class FlutterSecureAppAppearanceKeyValueStore
    implements AppAppearanceKeyValueStore {
  /// Memakai adapter plugin yang diberikan atau membuat adapter platform.
  FlutterSecureAppAppearanceKeyValueStore({FlutterSecureStorage? storage})
    : _storage = storage ?? FlutterSecureStorage();

  final FlutterSecureStorage _storage;

  /// Membaca nilai tersimpan dari secure storage.
  @override
  Future<String?> read(String key) => _storage.read(key: key);

  /// Menulis nilai tersimpan ke secure storage.
  @override
  Future<void> write(String key, String value) =>
      _storage.write(key: key, value: value);
}

/// Mengodekan preferensi akun menjadi JSON pada secure storage.
class FlutterSecureAppAppearanceRepository implements AppAppearanceRepository {
  /// Memakai penyimpanan yang diberikan atau secure storage platform.
  FlutterSecureAppAppearanceRepository({AppAppearanceKeyValueStore? storage})
    : _storage = storage ?? FlutterSecureAppAppearanceKeyValueStore();

  static const _keyPrefix = 'cortex.app_appearance.v1.';
  final AppAppearanceKeyValueStore _storage;

  /// Memulihkan preferensi akun atau nilai awal bila belum tersimpan.
  @override
  Future<AppAppearancePreferences> load(String accountId) async {
    final value = await _storage.read(_keyFor(accountId));
    if (value == null) return const AppAppearancePreferences();
    final Object? decoded;
    try {
      decoded = jsonDecode(value);
    } on FormatException {
      throw AppAppearanceFormatException('Stored appearance JSON is invalid');
    }
    if (decoded is! Map<String, dynamic>) {
      throw AppAppearanceFormatException('Stored appearance must be an object');
    }
    final themeValue = decoded['theme_mode'];
    final colorThemeValue = decoded['color_theme'] ?? AppColorTheme.cortex.name;
    final fontValue = decoded['font_family'];
    final fontSizeValue = decoded['font_size'] ?? AppFontSize.medium.name;
    final theme = AppThemeMode.values.where(
      (candidate) => candidate.storageValue == themeValue,
    );
    final colorTheme = AppColorTheme.values.where(
      (candidate) => candidate.storageValue == colorThemeValue,
    );
    final font = AppFontFamily.values.where(
      (candidate) => candidate.storageValue == fontValue,
    );
    final fontSize = AppFontSize.values.where(
      (candidate) => candidate.name == fontSizeValue,
    );
    if (theme.length != 1 ||
        colorTheme.length != 1 ||
        font.length != 1 ||
        fontSize.length != 1) {
      throw AppAppearanceFormatException(
        'Stored appearance contains an unsupported theme or typography value',
      );
    }
    return AppAppearancePreferences(
      themeMode: theme.single,
      colorTheme: colorTheme.single,
      fontFamily: font.single,
      fontSize: fontSize.single,
    );
  }

  /// Menyimpan preferensi lengkap sebagai satu nilai akun.
  @override
  Future<void> save(String accountId, AppAppearancePreferences preferences) =>
      _storage.write(
        _keyFor(accountId),
        jsonEncode(<String, String>{
          'theme_mode': preferences.themeMode.storageValue,
          'color_theme': preferences.colorTheme.storageValue,
          'font_family': preferences.fontFamily.storageValue,
          'font_size': preferences.fontSize.name,
        }),
      );

  /// Membuat kunci aman yang unik untuk identitas akun.
  String _keyFor(String accountId) {
    final normalized = accountId.trim();
    if (normalized.isEmpty) {
      throw ArgumentError.value(accountId, 'accountId', 'must not be empty');
    }
    final encoded = base64Url
        .encode(utf8.encode(normalized))
        .replaceAll('=', '');
    return '$_keyPrefix$encoded';
  }
}
