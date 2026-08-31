// Purpose: verify F134-T16 login-only entry, primary navigation, and retained
// settings validation. Login doubles are confined to this isolated widget test.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/app.dart';
import 'package:cortex_research_client/core/navigation/app_routes.dart';
import 'package:cortex_research_client/features/onboarding/onboarding_controller.dart';
import 'package:cortex_research_client/features/settings/settings_controller.dart';
import 'package:cortex_research_client/features/settings/settings_models.dart';
import 'package:cortex_research_client/features/settings/settings_screen.dart';

void main() {
  testWidgets('ready login opens Today without a profile setup wizard', (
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

    expect(find.text('Masuk'), findsWidgets);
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

    expect(find.text('Today'), findsWidgets);
    expect(find.text('Daftar paper hari ini'), findsOneWidget);
  });

  testWidgets('provisioning failure is deterministic and never opens wizard', (
    tester,
  ) async {
    await tester.pumpWidget(
      const CortexResearchApp(
        session: SessionState(isActive: true, isSetupComplete: false),
        initialPath: AppRoutes.today,
        loginGateMessage:
            'Profil pemilik belum diprovisioning. Hubungi operator aplikasi.',
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('profile-provisioning-error')), findsOneWidget);
    expect(find.text('Profil belum siap'), findsOneWidget);
    expect(find.byKey(const ValueKey('goal-field')), findsNothing);
    expect(find.byKey(const ValueKey('topic-field')), findsNothing);
  });

  testWidgets('four primary areas and notification inbox are reachable', (
    tester,
  ) async {
    await tester.pumpWidget(
      const CortexResearchApp(
        session: SessionState(isActive: true),
        initialPath: AppRoutes.today,
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byType(NavigationBar), findsOneWidget);
    expect(find.byKey(const ValueKey('primary-tab-today')), findsOneWidget);
    expect(find.byKey(const ValueKey('primary-tab-pending')), findsOneWidget);
    expect(find.byKey(const ValueKey('primary-tab-library')), findsOneWidget);
    expect(find.byKey(const ValueKey('primary-tab-settings')), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('primary-tab-pending')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Pending'), findsWidgets);

    await tester.tap(find.byKey(const ValueKey('primary-tab-library')));
    await tester.pumpAndSettle();
    expect(find.text('Library'), findsWidgets);

    await tester.tap(find.byKey(const ValueKey('primary-tab-settings')));
    await tester.pumpAndSettle();
    expect(find.text('Pengaturan'), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('notification-bell')));
    await tester.pumpAndSettle();
    expect(find.text('Notifications'), findsOneWidget);
  });

  testWidgets('wide shell uses a navigation rail', (tester) async {
    await tester.binding.setSurfaceSize(const Size(1000, 800));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(
      const CortexResearchApp(
        session: SessionState(isActive: true),
        initialPath: AppRoutes.today,
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byType(NavigationRail), findsOneWidget);
    expect(find.byKey(const ValueKey('notification-bell')), findsOneWidget);
  });

  testWidgets(
    'settings shows field-specific error and training-help label changes',
    (tester) async {
      const initial = SettingsSnapshot(
        timezone: 'Asia/Jakarta',
        fetchTime: '08:00',
        notificationTime: '09:00',
        goal: 'Goal valid',
        topic: 'Topic valid',
        category: 'machine-learning',
        trainingHelp: true,
      );
      final controller = SettingsController(
        repository: FakeSettingsRepository(saved: initial),
        initial: initial,
      );
      await tester.pumpWidget(
        MaterialApp(home: SettingsScreen(controller: controller)),
      );

      await tester.enterText(
        find.byKey(const ValueKey('settings-fetchTime-field')),
        'bad-time',
      );
      await controller.saveChanges();
      await tester.pump();
      expect(
        find.text('Gunakan format HH:MM untuk Asia/Jakarta.'),
        findsOneWidget,
      );
      expect(controller.goal, 'Goal valid');

      await tester.tap(
        find.byKey(const ValueKey('settings-training-help-toggle')),
      );
      await tester.pump();
      expect(find.text('Label bantuan nonaktif'), findsOneWidget);
    },
  );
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
