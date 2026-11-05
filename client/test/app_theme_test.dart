// Memverifikasi palet kedua mode, token tema, dan font sistem luring.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/theme/app_theme.dart';
import 'package:cortex_research_client/core/ui/app_controls.dart';
import 'package:cortex_research_client/core/ui/research_design.dart';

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

  testWidgets(
    'shared controls and editorial headings respect font preferences',
    (tester) async {
      for (final family in AppFontFamily.values) {
        final theme = AppTheme.forPreferences(
          AppAppearancePreferences(
            fontFamily: family,
            fontSize: AppFontSize.large,
          ),
        );
        await tester.pumpWidget(
          MaterialApp(
            theme: theme,
            themeAnimationDuration: Duration.zero,
            home: Builder(
              builder: (context) {
                final heading = researchTitleStyle(context);
                expect(
                  heading.fontFamily,
                  family == AppFontFamily.systemSans
                      ? 'Newsreader'
                      : family.flutterFamily,
                );
                expect(
                  heading.fontSize,
                  closeTo(20 * AppFontSize.large.scale, 0.01),
                );
                return Scaffold(
                  body: AppPrimaryButton(label: 'Continue', onPressed: () {}),
                );
              },
            ),
          ),
        );
        final button = tester.widget<FilledButton>(find.byType(FilledButton));
        final style = button.style!.textStyle!.resolve({})!;
        expect(style.fontFamily, family.flutterFamily ?? 'InstrumentSans');
        expect(style.fontSize, closeTo(15 * AppFontSize.large.scale, 0.01));
        expect(
          theme.segmentedButtonTheme.style!.textStyle!.resolve({})!.fontFamily,
          family.flutterFamily ?? 'InstrumentSans',
        );
      }
    },
  );

  test('legacy dark theme accessor keeps the Slate and Copper scheme', () {
    expect(AppTheme.dark.colorScheme.primary, AppColors.copper);
    expect(AppTheme.dark.scaffoldBackgroundColor, AppColors.background);
  });

  test('cortex theme matches the design palette in both modes', () {
    final dark = AppThemeTokens.forTheme(
      AppColorTheme.cortex,
      AppThemeMode.dark,
    );
    final light = AppThemeTokens.forTheme(
      AppColorTheme.cortex,
      AppThemeMode.light,
    );

    expect(dark.background, const Color(0xFF14171C));
    expect(dark.surface, const Color(0xFF1C2027));
    expect(dark.surface2, const Color(0xFF232830));
    expect(dark.border, const Color(0xFF2B3038));
    expect(dark.borderStrong, const Color(0xFF3A4049));
    expect(dark.ink, const Color(0xFFE8E6E1));
    expect(dark.ink2, const Color(0xFFB4B2AB));
    expect(dark.inkSoft, const Color(0xFF9296A0));
    expect(dark.inkFaint, const Color(0xFF6B717C));
    expect(dark.copper, const Color(0xFFE0A458));
    expect(dark.steel, const Color(0xFF4D7EA8));
    expect(dark.steelText, const Color(0xFF8DB4D6));
    expect(dark.sage, const Color(0xFF6FA089));
    expect(dark.sageText, const Color(0xFF8FBFA8));
    expect(dark.terracotta, const Color(0xFFC1665A));
    expect(dark.terracottaText, const Color(0xFFD9857A));

    expect(light.background, const Color(0xFFF6F4EF));
    expect(light.surface, const Color(0xFFFFFFFF));
    expect(light.surface2, const Color(0xFFECE8DF));
    expect(light.border, const Color(0xFFDEDAD0));
    expect(light.borderStrong, const Color(0xFFC9C3B6));
    expect(light.ink, const Color(0xFF1B1E24));
    expect(light.ink2, const Color(0xFF454A54));
    expect(light.inkSoft, const Color(0xFF5F646F));
    expect(light.inkFaint, const Color(0xFF8A8E97));
    expect(light.copper, const Color(0xFF8F550A));
    expect(light.steel, const Color(0xFF2D5F8C));
    expect(light.sage, const Color(0xFF2B7352));
    expect(light.terracotta, const Color(0xFFA8473B));
  });

  test('parchment theme matches the warm paper palette in both modes', () {
    final light = AppThemeTokens.forTheme(
      AppColorTheme.parchment,
      AppThemeMode.light,
    );
    final dark = AppThemeTokens.forTheme(
      AppColorTheme.parchment,
      AppThemeMode.dark,
    );

    expect(light.background, const Color(0xFFF6EFE2));
    expect(light.surface, const Color(0xFFEAD9BE));
    expect(light.surface2, const Color(0xFFDFCAA9));
    expect(light.ink, const Color(0xFF2C241D));
    expect(light.inkSoft, const Color(0xFF8A7A66));
    expect(light.copper, const Color(0xFFCF6B45));
    expect(light.onCopper, const Color(0xFFFFF8EC));
    expect(light.steel, const Color(0xFF6E5170));
    expect(light.steelTint, const Color(0xFFEFE6EE));
    expect(light.sage, const Color(0xFF5E9E82));
    expect(light.terracotta, const Color(0xFFA94F30));

    expect(dark.background, const Color(0xFF1B1611));
    expect(dark.surface, const Color(0xFF241E17));
    expect(dark.ink, const Color(0xFFF0E8DB));
    expect(dark.copper, const Color(0xFFD98157));
    expect(dark.steel, const Color(0xFFA98BB4));
    expect(dark.sage, const Color(0xFF7FBF9F));
    expect(dark.terracotta, const Color(0xFFD97F73));
  });

  test('indigo theme matches the engineered palette in both modes', () {
    final light = AppThemeTokens.forTheme(
      AppColorTheme.indigo,
      AppThemeMode.light,
    );
    final dark = AppThemeTokens.forTheme(
      AppColorTheme.indigo,
      AppThemeMode.dark,
    );

    expect(light.background, const Color(0xFFF3F4F9));
    expect(light.surface, const Color(0xFFFFFFFF));
    expect(light.copper, const Color(0xFF3A41B5));
    expect(light.steel, const Color(0xFF14696F));
    expect(light.sage, const Color(0xFF3F8F62));
    expect(light.terracotta, const Color(0xFFB4454C));

    expect(dark.background, const Color(0xFF101218));
    expect(dark.surface, const Color(0xFF181B24));
    expect(dark.copper, const Color(0xFF8B9BE8));
    expect(dark.steel, const Color(0xFF6FB9C9));
    expect(dark.sage, const Color(0xFF6FBF8F));
    expect(dark.terracotta, const Color(0xFFD97A80));
  });

  test('forPreferences applies the selected color theme and scheme roles', () {
    final theme = AppTheme.forPreferences(
      const AppAppearancePreferences(
        themeMode: AppThemeMode.light,
        colorTheme: AppColorTheme.parchment,
      ),
    );
    final tokens = theme.extension<AppThemeTokens>()!;

    expect(theme.scaffoldBackgroundColor, const Color(0xFFF6EFE2));
    expect(theme.colorScheme.primary, const Color(0xFFCF6B45));
    expect(theme.colorScheme.secondary, const Color(0xFF6E5170));
    expect(theme.colorScheme.error, const Color(0xFFA94F30));
    expect(theme.colorScheme.onSurfaceVariant, tokens.ink2);
    expect(theme.colorScheme.outlineVariant, tokens.borderStrong);
  });

  test('forMode delegates to the cortex theme', () {
    final delegated = AppThemeTokens.forMode(AppThemeMode.dark);
    final direct = AppThemeTokens.forTheme(
      AppColorTheme.cortex,
      AppThemeMode.dark,
    );

    expect(delegated.background, direct.background);
    expect(delegated.copper, direct.copper);
  });
}
