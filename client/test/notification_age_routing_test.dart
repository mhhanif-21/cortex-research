// Purpose: verify the 24-hour age routing of daily-list notification deep links.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/navigation/app_routes.dart';
import 'package:cortex_research_client/features/notifications/core_notification_repository.dart';
import 'package:cortex_research_client/features/notifications/notification_deeplink.dart';
import 'package:cortex_research_client/features/notifications/notification_inbox_screen.dart';
import 'package:cortex_research_client/features/notifications/notification_models.dart';
import 'support/fake_core_api_client.dart';

void main() {
  const ownedId = '11111111-1111-1111-1111-111111111111';
  const freshId = 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa';
  const oldId = 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb';
  const session = SessionState(
    isActive: true,
    scopedResourceIds: <String>{ownedId},
  );

  NotificationEvent buildEvent({
    required String eventType,
    required String deepLink,
    int ageHours = 2,
    bool isExpired = false,
  }) {
    return NotificationEvent.tryParse(<String, Object?>{
      'notification_id': 'notification-1',
      'event_type': eventType,
      'title': 'Pembaruan daftar harian',
      'body': 'Buka Cortex Research untuk melihat pembaruan.',
      'deep_link': deepLink,
      'correlation_id': 'correlation-1',
      'created_at': '2026-08-17T00:00:00Z',
      'age_hours': ageHours,
      'is_expired': isExpired,
    }).event!;
  }

  test(
    'daily list younger than 24 hours routes to the paper selection page',
    () {
      final event = buildEvent(
        eventType: 'daily_reminder',
        deepLink: '/daily-lists/2026-02-01',
      );

      final decision = NotificationDeepLinkAuthorizer().authorizeEvent(
        event,
        session,
      );

      expect(decision.isAllowed, isTrue);
      expect(decision.routeName, AppRoutes.dailyListSelection('2026-02-01'));
      expect(decision.resourceId, '2026-02-01');
    },
  );

  test('daily list at or beyond 24 hours routes to the dated history page', () {
    final event = buildEvent(
      eventType: 'daily_reminder',
      deepLink: '/daily-lists/2026-01-31',
      ageHours: 26,
      isExpired: true,
    );

    final decision = NotificationDeepLinkAuthorizer().authorizeEvent(
      event,
      session,
    );

    expect(decision.isAllowed, isTrue);
    expect(decision.routeName, AppRoutes.dailyListHistory('2026-01-31'));
    expect(decision.resourceId, '2026-01-31');
  });

  test('every daily-list event under 24 hours opens paper selection', () {
    for (final eventType in const <String>[
      'daily_list_ready',
      'daily_reminder',
      'inactivity_papers_selected',
    ]) {
      final event = buildEvent(
        eventType: eventType,
        deepLink: '/daily-lists/2026-02-01',
        ageHours: 23,
      );

      final decision = NotificationDeepLinkAuthorizer().authorizeEvent(
        event,
        session,
      );

      expect(decision.isAllowed, isTrue, reason: eventType);
      expect(
        decision.routeName,
        AppRoutes.dailyListSelection('2026-02-01'),
        reason: eventType,
      );
      expect(decision.resourceId, '2026-02-01', reason: eventType);
    }
  });

  test('every daily-list event at or beyond 24 hours opens dated history', () {
    for (final eventType in const <String>[
      'daily_list_ready',
      'daily_reminder',
      'inactivity_papers_selected',
    ]) {
      final event = buildEvent(
        eventType: eventType,
        deepLink: '/daily-lists/2026-01-31',
        ageHours: 24,
        isExpired: true,
      );

      final decision = NotificationDeepLinkAuthorizer().authorizeEvent(
        event,
        session,
      );

      expect(decision.isAllowed, isTrue, reason: eventType);
      expect(
        decision.routeName,
        AppRoutes.dailyListHistory('2026-01-31'),
        reason: eventType,
      );
      expect(decision.resourceId, '2026-01-31', reason: eventType);
    }
  });

  test('failed report deep links keep the pending route regardless of age', () {
    final event = buildEvent(
      eventType: 'report_failed',
      deepLink: '/papers/2601.00002',
      ageHours: 30,
      isExpired: true,
    );

    final decision = NotificationDeepLinkAuthorizer().authorizeEvent(
      event,
      session,
    );

    expect(decision.isAllowed, isTrue);
    expect(decision.routeName, AppRoutes.pending);
  });

  test('report deep links keep their canonical route regardless of age', () {
    final event = buildEvent(
      eventType: 'report_complete',
      deepLink: '/reports/$ownedId',
      ageHours: 30,
      isExpired: true,
    );

    final decision = NotificationDeepLinkAuthorizer().authorizeEvent(
      event,
      session,
    );

    expect(decision.isAllowed, isTrue);
    expect(decision.routeName, AppRoutes.report(ownedId));
    expect(decision.resourceId, ownedId);
  });

  testWidgets(
    'inbox opens fresh daily lists on selection and old ones on history',
    (tester) async {
      final client = FakeCoreApiClient()
        ..respondWith<Object?>(
          '/v1/notifications?page_size=25',
          ApiResult<Object?>.success(<String, Object?>{
            'items': <Object?>[
              _backendItem(
                id: freshId,
                title: 'Daftar paper segar',
                deepLink: '/daily-lists/2026-02-01',
                ageHours: 2,
                isExpired: false,
              ),
              _backendItem(
                id: oldId,
                title: 'Daftar paper lama',
                deepLink: '/daily-lists/2026-01-31',
                ageHours: 26,
                isExpired: true,
              ),
            ],
            'next_cursor': null,
            'unread_count': 2,
          }),
        );
      final repository = CoreNotificationRepository(
        client: client,
        metadataFactory: ({String? idempotencyKey}) => ApiRequestMetadata(
          correlationId: 'correlation-1',
          idempotencyKey: idempotencyKey,
        ),
      );
      final observer = _RecordingObserver();
      final navigatorKey = GlobalKey<NavigatorState>();
      final historyRoute = AppRoutes.dailyListHistory('2026-01-31');
      final selectionRoute = AppRoutes.dailyListSelection('2026-02-01');

      await tester.pumpWidget(
        MaterialApp(
          navigatorKey: navigatorKey,
          navigatorObservers: <NavigatorObserver>[observer],
          onGenerateRoute: (settings) {
            if (settings.name == AppRoutes.today) {
              return MaterialPageRoute<void>(
                settings: settings,
                builder: (_) => const Text('Paper selection'),
              );
            }
            if (settings.name == historyRoute) {
              return MaterialPageRoute<void>(
                settings: settings,
                builder: (_) => const Text('Daily history'),
              );
            }
            if (settings.name == selectionRoute) {
              return MaterialPageRoute<void>(
                settings: settings,
                builder: (_) => const Text('Daily list selection'),
              );
            }
            return MaterialPageRoute<void>(
              settings: settings,
              builder: (_) => NotificationInboxScreen(
                repository: repository,
                session: session,
                onDailyListRequested: (event) {
                  final decision = NotificationDeepLinkAuthorizer()
                      .authorizeEvent(event, session);
                  if (!decision.isAllowed) {
                    navigatorKey.currentState!.pushNamed('/not-found');
                    return;
                  }
                  final date = decision.resourceId!;
                  final route = event.isExpiredDailyList
                      ? AppRoutes.dailyListHistory(date)
                      : AppRoutes.dailyListSelection(date);
                  navigatorKey.currentState!.pushNamed(route);
                },
              ),
            );
          },
          initialRoute: AppRoutes.notifications,
        ),
      );
      await tester.pumpAndSettle();

      await tester.tap(
        find.byKey(const ValueKey('notification-open-$freshId')),
      );
      await tester.pumpAndSettle();

      expect(observer.lastRouteName, selectionRoute);
      expect(find.text('Daily list selection'), findsOneWidget);

      Navigator.of(tester.element(find.text('Daily list selection'))).pop();
      await tester.pumpAndSettle();

      await tester.ensureVisible(
        find.byKey(const ValueKey('notification-$oldId')),
      );
      expect(find.text('Selection closed'), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('notification-open-$oldId')));
      await tester.pumpAndSettle();

      expect(observer.lastRouteName, historyRoute);
      expect(find.text('Daily history'), findsOneWidget);
    },
  );
}

Map<String, Object?> _backendItem({
  required String id,
  required String title,
  required String deepLink,
  required int ageHours,
  required bool isExpired,
}) {
  return <String, Object?>{
    'id': id,
    'event_type': 'daily_reminder',
    'title': title,
    'body': 'Masih ada paper yang belum ditriase.',
    'deep_link': deepLink,
    'correlation_id': 'correlation-1',
    'created_at': '2026-08-17T00:00:00Z',
    'age_hours': ageHours,
    'is_expired': isExpired,
  };
}

class _RecordingObserver extends NavigatorObserver {
  String? lastRouteName;

  @override
  void didPush(Route<dynamic> route, Route<dynamic>? previousRoute) {
    lastRouteName = route.settings.name;
    super.didPush(route, previousRoute);
  }
}
