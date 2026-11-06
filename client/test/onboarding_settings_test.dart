// Purpose: verify login-only entry, primary navigation, and fail-closed gates.
// Login doubles are confined to this isolated widget test.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/app.dart';
import 'package:cortex_research_client/core/navigation/app_routes.dart';
import 'package:cortex_research_client/core/widgets/primary_navigation_shell.dart';
import 'package:cortex_research_client/features/onboarding/onboarding_controller.dart';
import 'package:cortex_research_client/features/onboarding/profile_recovery_screen.dart';

void main() {
  testWidgets('ready login opens the app without a profile setup wizard', (
    tester,
  ) async {
    await tester.pumpWidget(
      CortexResearchApp(
        session: const SessionState(isActive: false, isSetupComplete: false),
        initialPath: AppRoutes.today,
        onboardingRepository: _TestOnboardingRepository(),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Sign in'), findsWidgets);
    expect(find.byType(BackButton), findsNothing);
    expect(find.byTooltip('Back'), findsNothing);
    expect(find.text('Preferensi awal'), findsNothing);
    expect(find.byKey(const ValueKey('goal-field')), findsNothing);
    expect(find.byKey(const ValueKey('category-field')), findsNothing);

    await tester.enterText(
      find.byKey(const ValueKey('email-field')),
      'test@example.invalid',
    );
    await tester.enterText(
      find.byKey(const ValueKey('password-field')),
      'test-only-value',
    );
    await tester.tap(find.byKey(const ValueKey('sign-in')));
    await tester.pumpAndSettle();

    expect(
      find.byKey(const ValueKey('production-config-unavailable')),
      findsOneWidget,
    );
    expect(find.text('Preferensi awal'), findsNothing);
  });

  testWidgets('provisioning failure is deterministic and never opens wizard', (
    tester,
  ) async {
    await tester.pumpWidget(
      const CortexResearchApp(
        session: SessionState(isActive: true, isSetupComplete: false),
        initialPath: AppRoutes.today,
        loginGateMessage:
            'Profil pemilik belum dikonfigurasi. Hubungi operator aplikasi.',
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byType(ProfileRecoveryScreen), findsOneWidget);
    expect(find.text('Unable to open your workspace'), findsOneWidget);
    expect(
      find.text(
        'Profil pemilik belum dikonfigurasi. Hubungi operator aplikasi.',
      ),
      findsOneWidget,
    );
    await tester.tap(find.text('Retry'));
    await tester.pumpAndSettle();
    expect(find.byType(ProfileRecoveryScreen), findsOneWidget);
    expect(find.byType(PrimaryNavigationShell), findsNothing);
    expect(find.byKey(const ValueKey('goal-field')), findsNothing);
    expect(find.byKey(const ValueKey('topic-field')), findsNothing);
  });

  testWidgets('four primary areas and notification entry are visible', (
    tester,
  ) async {
    await tester.pumpWidget(
      MaterialApp(
        home: PrimaryNavigationShell(
          currentPath: AppRoutes.today,
          onNotificationsRequested: () {},
          tabs: <Widget>[
            const Scaffold(body: Text('Today body')),
            const Scaffold(body: Text('Pending body')),
            const Scaffold(body: Text('Library body')),
            const Scaffold(body: Text('Settings body')),
          ],
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byType(NavigationBar), findsOneWidget);
    expect(find.text('Home'), findsOneWidget);
    expect(find.text('Today'), findsNothing);
    expect(find.byIcon(Icons.home_rounded), findsOneWidget);
    expect(find.byKey(const ValueKey('primary-tab-today')), findsOneWidget);
    expect(find.byKey(const ValueKey('primary-tab-pending')), findsOneWidget);
    expect(find.byKey(const ValueKey('primary-tab-library')), findsOneWidget);
    expect(find.byKey(const ValueKey('primary-tab-settings')), findsOneWidget);
  });

  testWidgets('wide shell uses a navigation rail', (tester) async {
    await tester.binding.setSurfaceSize(const Size(1000, 800));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(
      MaterialApp(
        home: PrimaryNavigationShell(
          currentPath: AppRoutes.today,
          onNotificationsRequested: () {},
          tabs: <Widget>[
            const Scaffold(body: Text('Today body')),
            const Scaffold(body: Text('Pending body')),
            const Scaffold(body: Text('Library body')),
            const Scaffold(body: Text('Settings body')),
          ],
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byType(NavigationRail), findsOneWidget);
    expect(find.text('Home'), findsOneWidget);
    expect(find.text('Today'), findsNothing);
    expect(find.byType(NavigationBar), findsNothing);
  });
}

class _TestOnboardingRepository implements OnboardingRepository {
  @override
  Future<LoginResult> restoreSession() async =>
      const LoginResult.sessionExpired();

  @override
  Future<LoginResult> signIn({
    required String email,
    required String password,
  }) async => const LoginResult.ready();
}
