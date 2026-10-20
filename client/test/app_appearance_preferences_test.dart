// Memverifikasi pemulihan preferensi aplikasi per akun dan ketahanan data.

import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/theme/app_appearance.dart';
import 'package:cortex_research_client/core/theme/app_appearance_secure_storage.dart';
import 'package:cortex_research_client/features/reader/reader_preferences.dart';
import 'package:cortex_research_client/features/reader/reader_models.dart';

/// Menjalankan pemeriksaan preferensi tampilan aplikasi.
void main() {
  group('app appearance preferences', () {
    test('restores persisted preferences independently per account', () async {
      final keyValueStore = _MemoryKeyValueStore();
      final repository = FlutterSecureAppAppearanceRepository(
        storage: keyValueStore,
      );
      final first = AppAppearanceStore(
        repository: repository,
        accountId: 'account-a',
      );
      final second = AppAppearanceStore(
        repository: repository,
        accountId: 'account-b',
      );

      await first.setThemeMode(AppThemeMode.light);
      await first.setColorTheme(AppColorTheme.indigo);
      await first.setFontFamily(AppFontFamily.systemSerif);
      await first.setFontSize(AppFontSize.large);
      await second.restore();
      final restartedFirst = AppAppearanceStore(
        repository: repository,
        accountId: 'account-a',
      );
      await restartedFirst.restore();

      expect(restartedFirst.preferences.themeMode, AppThemeMode.light);
      expect(restartedFirst.preferences.colorTheme, AppColorTheme.indigo);
      expect(restartedFirst.preferences.fontFamily, AppFontFamily.systemSerif);
      expect(restartedFirst.preferences.fontSize, AppFontSize.large);
      expect(second.preferences, const AppAppearancePreferences());
      expect(const ReaderPreferences().theme, ReaderTheme.light);
      first.dispose();
      second.dispose();
      restartedFirst.dispose();
    });

    test('rejects malformed and unsupported stored values', () async {
      final keyValueStore = _MemoryKeyValueStore();
      final repository = FlutterSecureAppAppearanceRepository(
        storage: keyValueStore,
      );
      final account = 'broken-account';
      await keyValueStore.write(
        _storageKey(account),
        '{"theme_mode":"sepia","font_family":"downloaded_font"}',
      );

      await expectLater(
        repository.load(account),
        throwsA(isA<AppAppearanceFormatException>()),
      );
    });

    test('requires a nonempty account identifier', () {
      expect(
        () => AppAppearanceStore(
          repository: FlutterSecureAppAppearanceRepository(
            storage: _MemoryKeyValueStore(),
          ),
          accountId: ' ',
        ),
        throwsArgumentError,
      );
    });
  });

  test(
    'restores legacy appearance values with the default font size',
    () async {
      final keyValueStore = _MemoryKeyValueStore();
      final repository = FlutterSecureAppAppearanceRepository(
        storage: keyValueStore,
      );
      await keyValueStore.write(
        _storageKey('legacy-account'),
        '{"theme_mode":"dark","font_family":"system_sans"}',
      );

      final restored = await repository.load('legacy-account');

      expect(restored.fontSize, AppFontSize.medium);
      expect(restored.colorTheme, AppColorTheme.cortex);
    },
  );
}

/// Menghasilkan kunci yang sama dengan adapter untuk pengujian data rusak.
String _storageKey(String accountId) =>
    'cortex.app_appearance.v1.${base64Url.encode(utf8.encode(accountId)).replaceAll('=', '')}';

/// Menyediakan penyimpanan sementara yang hanya dipakai pengujian.
class _MemoryKeyValueStore implements AppAppearanceKeyValueStore {
  final Map<String, String> _values = <String, String>{};

  /// Membaca nilai sementara untuk kunci yang diberikan.
  @override
  Future<String?> read(String key) async => _values[key];

  /// Menyimpan nilai sementara untuk kunci yang diberikan.
  @override
  Future<void> write(String key, String value) async {
    _values[key] = value;
  }
}
