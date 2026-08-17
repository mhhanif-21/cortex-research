// Purpose: verify T02 onboarding, denied notification flow, field validation,
// Indonesian copy, and settings toggle behavior.

import 'package:flutter_test/flutter_test.dart';
import 'package:flutter/material.dart';

import 'package:cortex_research_client/app.dart';
import 'package:cortex_research_client/core/navigation/app_routes.dart';
import 'package:cortex_research_client/features/onboarding/onboarding_controller.dart';
import 'package:cortex_research_client/features/settings/settings_controller.dart';
import 'package:cortex_research_client/features/settings/settings_models.dart';
import 'package:cortex_research_client/features/settings/settings_screen.dart';

void main() {
  test('controller saves valid setup and retains Asia/Jakarta', () async {
    final repository = FakeOnboardingRepository();
    final controller = OnboardingController(repository: repository);
    await controller.signIn(email: 'owner@example.com', password: 'password123');
    controller.updateContext(newGoal: 'Menguji sistem', newTopic: 'RAG');

    final saved = await controller.saveSetup();

    expect(saved, isTrue);
    expect(repository.savedSettings?.timezone, 'Asia/Jakarta');
    expect(repository.savedSettings?.goal, 'Menguji sistem');
  });

  test('invalid schedule returns exact field error without changing goal/topic', () async {
    final controller = OnboardingController(repository: FakeOnboardingRepository());
    await controller.signIn(email: 'owner@example.com', password: 'password123');
    controller.updateSchedule(fetch: '25:90');
    controller.updateContext(newGoal: 'Valid goal', newTopic: 'Valid topic');

    final saved = await controller.saveSetup();

    expect(saved, isFalse);
    expect(controller.fieldErrors['fetchTime'], contains('HH:MM'));
    expect(controller.goal, 'Valid goal');
    expect(controller.topic, 'Valid topic');
  });

  test('denied notification permission is an allowed continuation state', () async {
    final repository = FakeOnboardingRepository();
    final controller = OnboardingController(repository: repository);
    await controller.signIn(email: 'owner@example.com', password: 'password123');

    await controller.requestNotificationPermission(allow: false);

    expect(controller.permissionState, NotificationPermissionState.denied);
    expect(controller.canConfigure, isTrue);
  });

  testWidgets('valid onboarding reaches Today after denied permission', (tester) async {
    final observer = _RecordingNavigatorObserver();
    await tester.pumpWidget(
      CortexResearchApp(
        session: const SessionState(isActive: false, isSetupComplete: false),
        initialPath: AppRoutes.onboarding,
        navigatorObservers: <NavigatorObserver>[observer],
      ),
    );
    await tester.enterText(find.byKey(const ValueKey('email-field')), 'owner@example.com');
    await tester.enterText(find.byKey(const ValueKey('password-field')), 'password123');
    await tester.tap(find.byKey(const ValueKey('sign-in')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('deny-notifications')));
    await tester.pump();
    await tester.enterText(find.byKey(const ValueKey('goal-field')), 'Menguji onboarding');
    await tester.enterText(find.byKey(const ValueKey('topic-field')), 'Flutter');
    final saveSetup = find.byKey(const ValueKey('save-setup'));
    tester.testTextInput.hide();
    await tester.drag(find.byType(ListView), const Offset(0, -900));
    await tester.pumpAndSettle();
    await tester.tap(saveSetup);
    await tester.pumpAndSettle();

    expect(observer.lastReplacedRouteName, AppRoutes.today);
    expect(observer.lastRouteName, AppRoutes.today);
    expect(find.text('Today'), findsOneWidget);
    expect(find.text('Onboarding required'), findsNothing);
    expect(find.text('Daftar paper hari ini'), findsOneWidget);
  });

  testWidgets('settings shows field-specific error and training-help label changes', (tester) async {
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
    await tester.pumpWidget(MaterialApp(home: SettingsScreen(controller: controller)));

    await tester.enterText(find.byKey(const ValueKey('settings-fetchTime-field')), 'bad-time');
    await controller.saveChanges();
    await tester.pump();
    expect(find.text('Gunakan format HH:MM untuk Asia/Jakarta.'), findsOneWidget);
    expect(controller.goal, 'Goal valid');

    await tester.tap(find.byKey(const ValueKey('settings-training-help-toggle')));
    await tester.pump();
    expect(find.text('Label bantuan nonaktif'), findsOneWidget);
  });
}

class _RecordingNavigatorObserver extends NavigatorObserver {
  String? lastRouteName;
  String? lastReplacedRouteName;

  @override
  void didPush(Route<dynamic> route, Route<dynamic>? previousRoute) {
    lastRouteName = route.settings.name;
    super.didPush(route, previousRoute);
  }

  @override
  void didReplace({Route<dynamic>? newRoute, Route<dynamic>? oldRoute}) {
    lastRouteName = newRoute?.settings.name;
    lastReplacedRouteName = newRoute?.settings.name;
    super.didReplace(newRoute: newRoute, oldRoute: oldRoute);
  }
}
