// Memverifikasi header utama tidak mewarisi Back dari riwayat Navigator.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/core/widgets/primary_navigation_shell.dart';

/// Menguji kebijakan header bersama pada route root dan pushed.
void main() {
  for (final title in ['Today', 'Activity', 'Library', 'Settings']) {
    testWidgets('$title has no implicit Back on a pushed route', (
      tester,
    ) async {
      var opened = 0;
      await tester.pumpWidget(
        MaterialApp(
          home: Builder(
            builder: (context) => TextButton(
              onPressed: () => Navigator.of(context).push(
                MaterialPageRoute<void>(
                  builder: (_) => Scaffold(
                    appBar: PrimaryTopBar(
                      title: Text(title),
                      onNotificationsRequested: () => opened++,
                    ),
                  ),
                ),
              ),
              child: const Text('Open'),
            ),
          ),
        ),
      );
      await tester.tap(find.text('Open'));
      await tester.pumpAndSettle();
      expect(find.byType(BackButton), findsNothing);
      expect(
        tester.widget<AppBar>(find.byType(AppBar)).automaticallyImplyLeading,
        isFalse,
      );
      await tester.tap(find.byKey(const ValueKey('notification-bell')));
      expect(opened, 1);
      await tester.binding.handlePopRoute();
      await tester.pumpAndSettle();
      expect(find.text('Open'), findsOneWidget);
    });
  }
}
