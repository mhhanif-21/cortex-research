// Memverifikasi identitas vektor pada ukuran kecil dan seluruh tema.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/core/branding/cortex_brand.dart';
import 'support/theme_conformance.dart';
import 'package:cortex_research_client/core/theme/app_theme.dart';
import 'package:cortex_research_client/core/widgets/primary_navigation_shell.dart';

/// Memastikan logo terbaca tanpa ketergantungan pada file desain atau jaringan.
void main() {
  testWidgets(
    'compact brand header stays on one line across themes and text scales',
    (tester) async {
      for (final scale in [1.0, 2.0]) {
        for (final palette in AppColorTheme.values) {
          for (final mode in AppThemeMode.values) {
            await pumpForTheme(
              tester,
              (_) => Scaffold(
                appBar: const PrimaryTopBar(
                  showBrand: true,
                  title: Text('Activity'),
                ),
              ),
              colorTheme: palette,
              mode: mode,
              size: const Size(320, 600),
              textScale: scale,
            );
            expect(find.text('Activity'), findsNothing);
            final label = tester.widget<Text>(find.text('Cortex Research'));
            expect(label.maxLines, 1);
            expect(label.style?.fontSize, 17);
            expect(find.byType(CortexMark), findsOneWidget);
            expect(tester.takeException(), isNull);
          }
        }
      }
    },
  );
  testWidgets('brand logo retains bounds and semantics on all six themes', (
    tester,
  ) async {
    for (final size in [16.0, 24.0, 48.0, 96.0]) {
      await pumpForAllThemes(
        tester,
        (_) => Scaffold(
          body: Center(child: CortexMark(size: size)),
        ),
      );
      expect(find.bySemanticsLabel('Cortex Research logo'), findsOneWidget);
      expect(tester.getSize(find.byType(CortexMark)), Size.square(size));
    }
  });
}
