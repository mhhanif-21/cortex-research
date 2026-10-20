// Memverifikasi layar System v2 pada enam kombinasi tema dan state port jujur.
// Skenario mencakup NotFound, ServiceError, Splash, dan runtime gate maintenance,
// update wajib, akses dicabut, serta default aman port yang belum tersedia.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/features/system/access_revoked_screen.dart';
import 'package:cortex_research_client/features/system/maintenance_screen.dart';
import 'package:cortex_research_client/features/system/not_found_screen.dart';
import 'package:cortex_research_client/features/system/runtime_gate_port.dart';
import 'package:cortex_research_client/features/system/runtime_gate_view.dart';
import 'package:cortex_research_client/features/system/service_error_screen.dart';
import 'package:cortex_research_client/features/system/splash_screen.dart';
import 'package:cortex_research_client/features/system/update_required_screen.dart';

import 'support/theme_conformance.dart';

void main() {
  testWidgets('not found renders safe copy without internal details', (
    tester,
  ) async {
    await pumpForAllThemes(tester, (_) => const NotFoundScreen());

    expect(find.byKey(const ValueKey('system-not-found')), findsOneWidget);
    expect(find.text('Page not found'), findsOneWidget);
    expect(find.textContaining('Exception'), findsNothing);
    expect(find.textContaining('Stack'), findsNothing);
  });

  testWidgets('service error renders safe copy and invokes retry', (
    tester,
  ) async {
    var retries = 0;
    await pumpForAllThemes(
      tester,
      (_) => ServiceErrorScreen(onRetry: () => retries++),
    );

    expect(find.byKey(const ValueKey('system-service-error')), findsOneWidget);
    expect(find.text('Cannot load'), findsOneWidget);
    expect(find.textContaining('Exception'), findsNothing);

    await tester.tap(find.text('Try again'));
    expect(retries, 1);
  });

  testWidgets('splash renders branded loading with optional message', (
    tester,
  ) async {
    await pumpForAllThemes(
      tester,
      (_) => const SplashScreen(message: 'Preparing your workspace'),
    );

    expect(find.byKey(const ValueKey('system-splash')), findsOneWidget);
    expect(find.text('Cortex'), findsOneWidget);
    expect(find.text('Research'), findsOneWidget);
    expect(find.text('Preparing your workspace'), findsOneWidget);
    expect(find.byType(CircularProgressIndicator), findsNothing);
  });

  testWidgets('maintenance gate appears only from a real snapshot', (
    tester,
  ) async {
    await pumpForAllThemes(
      tester,
      (_) => const RuntimeGateView(
        port: _StubRuntimeGatePort(
          RuntimeGateSnapshot(
            state: RuntimeGateState.maintenance,
            message: 'Scheduled maintenance until 09:00 WIB.',
          ),
        ),
        child: Text('protected content'),
      ),
    );

    expect(find.byKey(const ValueKey('system-maintenance')), findsOneWidget);
    expect(find.text('Scheduled maintenance until 09:00 WIB.'), findsOneWidget);
    expect(find.text('protected content'), findsNothing);
  });

  testWidgets('update required gate uses snapshot message and store url', (
    tester,
  ) async {
    await pumpForAllThemes(
      tester,
      (_) => RuntimeGateView(
        port: _StubRuntimeGatePort(
          RuntimeGateSnapshot(
            state: RuntimeGateState.updateRequired,
            message: 'A newer build is available.',
            storeUrl: Uri.parse('https://play.google.com/store/apps/details'),
          ),
        ),
        child: const Text('protected content'),
      ),
    );

    expect(
      find.byKey(const ValueKey('system-update-required')),
      findsOneWidget,
    );
    expect(find.text('A newer build is available.'), findsOneWidget);
    expect(find.textContaining('play.google.com'), findsOneWidget);
    expect(find.text('protected content'), findsNothing);
  });

  testWidgets('access revoked gate appears only from a real snapshot', (
    tester,
  ) async {
    await pumpForAllThemes(
      tester,
      (_) => const RuntimeGateView(
        port: _StubRuntimeGatePort(
          RuntimeGateSnapshot(
            state: RuntimeGateState.accessRevoked,
            message: 'Workspace membership removed.',
          ),
        ),
        child: Text('protected content'),
      ),
    );

    expect(find.byKey(const ValueKey('system-access-revoked')), findsOneWidget);
    expect(find.text('Workspace membership removed.'), findsOneWidget);
    expect(find.text('protected content'), findsNothing);
  });

  testWidgets('unavailable runtime gate port keeps the normal state', (
    tester,
  ) async {
    await pumpForAllThemes(
      tester,
      (_) => const RuntimeGateView(
        port: UnavailableRuntimeGatePort(),
        child: Text('normal content'),
      ),
    );

    expect(find.text('normal content'), findsOneWidget);
    expect(find.byKey(const ValueKey('system-maintenance')), findsNothing);
    expect(find.byKey(const ValueKey('system-update-required')), findsNothing);
    expect(find.byKey(const ValueKey('system-access-revoked')), findsNothing);
  });

  testWidgets('system screens hold at text scale 1.3 on all themes', (
    tester,
  ) async {
    await pumpForAllThemes(
      tester,
      (_) => const NotFoundScreen(),
      textScale: 1.3,
    );
    await pumpForAllThemes(
      tester,
      (_) => ServiceErrorScreen(onRetry: () {}),
      textScale: 1.3,
    );
    await pumpForAllThemes(
      tester,
      (_) => UpdateRequiredScreen(
        storeUrl: Uri.parse('https://apps.apple.com/app/id000000000'),
        onUpdate: () {},
      ),
      textScale: 1.3,
    );
    await pumpForAllThemes(
      tester,
      (_) => AccessRevokedScreen(onSignOut: () {}),
      textScale: 1.3,
    );
    await pumpForAllThemes(
      tester,
      (_) => const MaintenanceScreen(),
      textScale: 1.3,
    );
    await pumpForAllThemes(tester, (_) => const SplashScreen(), textScale: 1.3);
  });
}

/// Port uji yang mengembalikan snapshot gate tetap tanpa data palsu runtime.
class _StubRuntimeGatePort implements RuntimeGatePort {
  /// Membuat port uji dengan snapshot yang dikembalikan apa adanya.
  const _StubRuntimeGatePort(this.snapshot);

  final RuntimeGateSnapshot snapshot;

  @override
  Future<RuntimeGateSnapshot> load() async => snapshot;
}
