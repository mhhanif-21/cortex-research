// Mendefinisikan katalog font dan penerapan font platform yang tersedia luring.
// Katalog memakai keluarga font sistem agar tampilan tidak menunggu unduhan jaringan.

import 'package:flutter/material.dart';

import 'app_appearance.dart';

/// Menyediakan katalog font sistem dan penerapannya ke style Flutter.
abstract final class AppTypography {
  static const supportedFontFamilies = AppFontFamily.values;

  /// Mengatur font keluarga sistem pada satu style.
  static TextStyle applyFont(TextStyle style, AppFontFamily family) =>
      style.copyWith(fontFamily: family.flutterFamily ?? 'InstrumentSans');

  /// Mengatur font keluarga sistem pada seluruh text theme.
  static TextTheme applyToTheme(TextTheme theme, AppFontFamily family) =>
      theme.apply(fontFamily: family.flutterFamily ?? 'InstrumentSans');
}
