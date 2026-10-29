// Memverifikasi identitas akun tanpa UUID dan aksi bantuan yang benar-benar terhubung.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/features/settings/settings_account_section.dart';

/// Menguji kontrak aksi akun pada komponen yang dipakai halaman utama dan detail.
void main() {
  testWidgets('email is information while Help and About are working actions', (
    tester,
  ) async {
    var help = 0;
    var about = 0;
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SettingsAccountSection(
            accountLabel: 'owner@example.com',
            onHelp: () => help++,
            onAbout: () => about++,
          ),
        ),
      ),
    );
    expect(find.text('owner@example.com'), findsOneWidget);
    expect(find.text('Signed in as'), findsNothing);
    await tester.tap(find.byKey(const ValueKey('settings-help')));
    await tester.tap(find.byKey(const ValueKey('settings-about')));
    expect(help, 1);
    expect(about, 1);
    expect(tester.takeException(), isNull);
  });
}
