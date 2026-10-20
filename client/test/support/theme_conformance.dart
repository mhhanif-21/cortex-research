// Menyediakan helper pengujian tema agar setiap layar diuji pada enam kombinasi.
// Helper menonaktifkan animasi agar snapshot widget deterministik.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/theme/app_theme.dart';

/// Memompa widget pada tiga tema warna dan dua mode tampilan.
Future<void> pumpForAllThemes(
  WidgetTester tester,
  Widget Function(BuildContext context) builder, {
  Size size = const Size(390, 844),
  double textScale = 1.0,
  bool disableAnimations = true,
}) async {
  addTearDown(() => tester.binding.setSurfaceSize(null));
  for (final colorTheme in AppColorTheme.values) {
    for (final mode in AppThemeMode.values) {
      await pumpForTheme(
        tester,
        builder,
        colorTheme: colorTheme,
        mode: mode,
        size: size,
        textScale: textScale,
        disableAnimations: disableAnimations,
      );
    }
  }
}

/// Memompa widget pada satu kombinasi tema dan mode.
Future<void> pumpForTheme(
  WidgetTester tester,
  Widget Function(BuildContext context) builder, {
  required AppColorTheme colorTheme,
  required AppThemeMode mode,
  Size size = const Size(390, 844),
  double textScale = 1.0,
  bool disableAnimations = true,
}) async {
  await tester.binding.setSurfaceSize(size);
  final preferences = AppAppearancePreferences(
    colorTheme: colorTheme,
    themeMode: mode,
  );
  await tester.pumpWidget(
    MaterialApp(
      theme: AppTheme.forPreferences(preferences),
      builder: (context, child) => MediaQuery(
        data: MediaQuery.of(context).copyWith(
          textScaler: TextScaler.linear(textScale),
          disableAnimations: disableAnimations,
        ),
        child: child!,
      ),
      home: Builder(builder: builder),
    ),
  );
  await tester.pumpAndSettle();
  expect(
    tester.takeException(),
    isNull,
    reason: 'Layar gagal pada tema $colorTheme mode $mode.',
  );
}
