// Memverifikasi pemulihan profil dan pencegahan request ganda tanpa memulai ulang app.
import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/features/onboarding/profile_recovery_screen.dart';
import 'package:cortex_research_client/features/onboarding/onboarding_controller.dart';

/// Memeriksa hasil provider dan lifecycle widget pada operasi retry.
void main() {
  testWidgets('retry remains single flight and can recover after failure', (
    tester,
  ) async {
    var calls = 0;
    final pending = Completer<LoginResult>();
    await tester.pumpWidget(
      MaterialApp(
        home: ProfileRecoveryScreen(
          message: 'Connection unavailable',
          onRetry: () {
            calls++;
            return calls == 1
                ? pending.future
                : Future.value(const LoginResult.ready());
          },
        ),
      ),
    );
    await tester.tap(find.text('Retry'));
    await tester.pump();
    expect(find.text('Retry'), findsNothing);
    expect(calls, 1);
    pending.complete(const LoginResult.unavailable());
    await tester.pumpAndSettle();
    expect(find.text('Retry'), findsOneWidget);
    await tester.tap(find.text('Retry'));
    await tester.pumpAndSettle();
    expect(calls, 2);
    expect(tester.takeException(), isNull);
  });
  testWidgets(
    'missing profile remains distinct from temporary transport failure',
    (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          home: ProfileRecoveryScreen(
            message: 'Unavailable',
            onRetry: () async => const LoginResult.profileNotProvisioned(),
          ),
        ),
      );
      await tester.tap(find.text('Retry'));
      await tester.pumpAndSettle();
      expect(find.text('Profile not available'), findsOneWidget);
    },
  );
}
