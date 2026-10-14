// Memverifikasi palet kedua mode, token tema, dan font sistem luring.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/theme/app_theme.dart';

/// Menjalankan pemeriksaan tema aplikasi.
void main() {
  test(
    'light and dark themes publish distinct palettes and semantic tokens',
    () {
      final light = AppTheme.light;
      final dark = AppTheme.dark;
      final lightTokens = light.extension<AppThemeTokens>();
      final darkTokens = dark.extension<AppThemeTokens>();

      expect(light.brightness, Brightness.light);
      expect(dark.brightness, Brightness.dark);
      expect(
        light.scaffoldBackgroundColor,
        isNot(dark.scaffoldBackgroundColor),
      );
      expect(lightTokens?.surface, isNot(darkTokens?.surface));
      expect(lightTokens?.ink, isNot(darkTokens?.ink));
      expect(light.colorScheme.primary, lightTokens?.copper);
    },
  );

  test('selected system font is applied without network font loading', () {
    final theme = AppTheme.forPreferences(
      const AppAppearancePreferences(
        themeMode: AppThemeMode.light,
        fontFamily: AppFontFamily.systemSerif,
      ),
    );

    expect(theme.textTheme.bodyMedium?.fontFamily, 'serif');
    expect(
      AppTypography.supportedFontFamilies,
      containsAll(<AppFontFamily>[
        AppFontFamily.systemSans,
        AppFontFamily.systemSerif,
        AppFontFamily.systemMonospace,
      ]),
    );
  });

  test('selected global font size scales application typography', () {
    final defaultTheme = AppTheme.forPreferences(
      const AppAppearancePreferences(),
    );
    final largeTheme = AppTheme.forPreferences(
      const AppAppearancePreferences(fontSize: AppFontSize.large),
    );

    expect(
      largeTheme.textTheme.bodyMedium!.fontSize,
      greaterThan(defaultTheme.textTheme.bodyMedium!.fontSize!),
    );
  });

  test('legacy dark theme accessor keeps the Slate and Copper scheme', () {
    expect(AppTheme.dark.colorScheme.primary, AppColors.copper);
    expect(AppTheme.dark.scaffoldBackgroundColor, AppColors.background);
  });
}
