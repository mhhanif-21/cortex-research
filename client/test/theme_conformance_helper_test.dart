// Memverifikasi helper tema: enam kombinasi, skala teks, dan animasi nonaktif.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/theme/app_theme.dart';
import 'support/theme_conformance.dart';

void main() {
  testWidgets('helper renders the same widget for all six combinations', (
    tester,
  ) async {
    final observed = <int>{};
    for (final colorTheme in AppColorTheme.values) {
      for (final mode in AppThemeMode.values) {
        final preferences = AppAppearancePreferences(
          colorTheme: colorTheme,
          themeMode: mode,
        );
        final expected = AppTheme.forPreferences(
          preferences,
        ).colorScheme.primary.toARGB32();
        late int seen;
        await pumpForTheme(
          tester,
          (context) {
            seen = Theme.of(context).colorScheme.primary.toARGB32();
            return Scaffold(
              backgroundColor: context.appThemeTokens.background,
              body: const Text('theme probe'),
            );
          },
          colorTheme: colorTheme,
          mode: mode,
        );
        expect(seen, expected, reason: 'Tema $colorTheme mode $mode.');
        observed.add(seen);
      }
    }
    expect(observed, hasLength(6));
    expect(find.text('theme probe'), findsOneWidget);
  });

  testWidgets('helper applies large text scale', (tester) async {
    late double scale;
    await pumpForTheme(
      tester,
      (context) {
        scale = MediaQuery.textScalerOf(context).scale(10);
        return const Scaffold(body: Text('scale probe'));
      },
      colorTheme: AppColorTheme.parchment,
      mode: AppThemeMode.light,
      textScale: 1.3,
    );
    expect(scale, closeTo(13, 0.01));
  });

  testWidgets('helper disables animations for deterministic pumps', (
    tester,
  ) async {
    late bool disabled;
    await pumpForTheme(
      tester,
      (context) {
        disabled = MediaQuery.disableAnimationsOf(context);
        return const Scaffold(body: Text('animation probe'));
      },
      colorTheme: AppColorTheme.indigo,
      mode: AppThemeMode.dark,
    );
    expect(disabled, isTrue);
  });
}
