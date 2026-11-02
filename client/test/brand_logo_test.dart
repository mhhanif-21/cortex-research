// Memverifikasi identitas vektor pada ukuran kecil dan seluruh tema.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/core/branding/cortex_brand.dart';
import 'support/theme_conformance.dart';

/// Memastikan logo terbaca tanpa ketergantungan pada file desain atau jaringan.
void main() {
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
