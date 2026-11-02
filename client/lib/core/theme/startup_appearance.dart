// Menyimpan snapshot visual nonrahasia untuk fase sebelum profil akun dipulihkan.
import 'package:flutter/services.dart';
import 'app_appearance.dart';
import 'app_theme_tokens.dart';

/// Menghubungkan preferensi startup dengan window Android tanpa mengganti storage akun.
class StartupAppearanceStore {
  /// Memakai channel platform atau boundary terisolasi untuk pengujian.
  const StartupAppearanceStore({
    this.channel = const MethodChannel('com.cortexresearch.client/appearance'),
  });
  final MethodChannel channel;

  /// Memulihkan hanya nilai katalog yang valid dan memakai fallback bila storage gagal.
  Future<AppAppearancePreferences> load() async {
    try {
      final raw = await channel
          .invokeMapMethod<String, dynamic>('load')
          .timeout(const Duration(seconds: 1));
      if (raw == null) return const AppAppearancePreferences();
      return AppAppearancePreferences(
        themeMode: AppThemeMode.values.byName(raw['theme_mode'] as String),
        colorTheme: AppColorTheme.values.byName(raw['color_theme'] as String),
        fontFamily: AppFontFamily.values.firstWhere(
          (value) => value.storageValue == raw['font_family'],
        ),
        fontSize: AppFontSize.values.byName(raw['font_size'] as String),
      );
    } on Object {
      return const AppAppearancePreferences();
    }
  }

  /// Menyinkronkan window dan snapshot setelah penyimpanan preferensi akun berhasil.
  Future<void> save(AppAppearancePreferences preferences) async {
    final colors = AppThemeTokens.forTheme(
      preferences.colorTheme,
      preferences.themeMode,
    );
    try {
      await channel.invokeMethod<void>('save', {
        'theme_mode': preferences.themeMode.name,
        'color_theme': preferences.colorTheme.name,
        'font_family': preferences.fontFamily.storageValue,
        'font_size': preferences.fontSize.name,
        'background': colors.background.toARGB32(),
      });
    } on MissingPluginException {
      // Platform selain Android tetap memakai tema Flutter tanpa mirror native.
    } on PlatformException {
      // Kegagalan mirror tidak membatalkan preferensi akun yang sudah tersimpan.
    }
  }

  /// Menghapus snapshot pada batas akun agar preferensi lama tidak diteruskan.
  Future<void> clear() async {
    try {
      await channel.invokeMethod<void>('clear');
    } on MissingPluginException {
      // Platform tanpa channel tidak memiliki snapshot native yang perlu dihapus.
    } on PlatformException {
      // Cache visual tidak boleh menghalangi proses keluar dari akun.
    }
  }
}
