// Purpose: verify T08 inbox persistence, payload privacy, and safe deeplink routing.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/navigation/app_routes.dart';
import 'package:cortex_research_client/features/notifications/notification_deeplink.dart';
import 'package:cortex_research_client/features/notifications/notification_handler.dart';
import 'package:cortex_research_client/features/notifications/notification_models.dart';
import 'package:cortex_research_client/features/notifications/notification_repository.dart';
import 'package:cortex_research_client/features/notifications/notification_screen.dart';
import 'package:cortex_research_client/features/notifications/notification_view_model.dart';

void main() {
  const ownedId = '11111111-1111-1111-1111-111111111111';
  const foreignId = '22222222-2222-2222-2222-222222222222';

  test('payload privacy rejects report content and provider fields', () {
    final result = NotificationEvent.tryParse({
      ..._payload(deepLink: '/today'),
      'report_content': 'private report text',
      'prompt': 'private prompt',
      'token': 'private token',
    });

    expect(result.isValid, isFalse);
    expect(result.error, contains('forbidden'));
  });

  test('nested forbidden and unknown fields never reach persistence', () async {
    final repository = _RecordingNotificationRepository();
    final handler = NotificationHandler(repository: repository);

    final nestedForbidden = await handler.handle(
      {
        ..._payload(deepLink: '/today'),
        'metadata': <String, Object?>{
          'tenant_id': 'cross-tenant-secret',
          'raw_signal': <String, Object?>{'private': 'payload'},
        },
      },
      pushSucceeds: false,
    );
    final unknownField = await handler.handle(
      {
        ..._payload(notificationId: 'notification-unknown'),
        'unexpected_field': 'must not be persisted',
      },
      pushSucceeds: false,
    );

    expect(nestedForbidden.isValid, isFalse);
    expect(unknownField.isValid, isFalse);
    expect(repository.persistCalls, 0);
  });

  test('inbox persists before failed push and deduplicates event id', () async {
    final repository = FakeNotificationRepository();
    final event = NotificationEvent.tryParse(_payload(deepLink: '/today')).event!;

    expect(
      await repository.persistBeforePush(event, pushSucceeds: false),
      isTrue,
    );
    expect(
      await repository.persistBeforePush(event, pushSucceeds: false),
      isFalse,
    );

    final stored = await repository.load();
    expect(stored, hasLength(1));
    expect(stored.single.pushFailed, isTrue);
  });

  test('allowlisted report deeplink requires session and resource scope', () {
    final authorizer = NotificationDeepLinkAuthorizer();
    const activeOwner = SessionState(
      isActive: true,
      scopedResourceIds: <String>{ownedId},
    );

    final allowed = authorizer.authorize('/reports/$ownedId', activeOwner);
    final foreign = authorizer.authorize('/reports/$foreignId', activeOwner);
    final unauthenticated = authorizer.authorize(
      '/reports/$ownedId',
      const SessionState(isActive: false),
    );

    final dailyHistory = authorizer.authorize(
      '/daily-lists/2026-09-20',
      activeOwner,
    );
    expect(dailyHistory.isAllowed, isTrue);
    expect(dailyHistory.routeName, AppRoutes.dailyListHistory('2026-09-20'));

    expect(allowed.isAllowed, isTrue);
    expect(allowed.routeName, AppRoutes.report(ownedId));
    expect(foreign.isAllowed, isFalse);
    expect(unauthenticated.isAllowed, isFalse);
  });

  test('parser rejects non-allowlisted and malformed links', () {
    final parser = NotificationDeepLinkParser();

    expect(parser.parse('https://example.com/reports/$ownedId'), isNull);
    expect(parser.parse('/reports/$ownedId?raw=true'), isNull);
    expect(parser.parse('/reports/not-a-uuid'), isNull);
    expect(parser.parse('/library?source=other'), isNull);
    expect(parser.parse('/library?source=autonomous')?.routeName, AppRoutes.library);
    expect(
      parser.parse('/daily-lists/2026-09-20')?.routeName,
      AppRoutes.dailyListHistory('2026-09-20'),
    );
  });

  testWidgets('inbox shows unread state and routes valid notification', (tester) async {
    final event = NotificationEvent.tryParse(
      _payload(
        notificationId: 'notification-1',
        eventType: 'report_ready',
        deepLink: '/reports/$ownedId',
      ),
    ).event!;
    final repository = FakeNotificationRepository(initial: <NotificationEvent>[event]);
    final viewModel = NotificationViewModel(repository: repository);
    final observer = _RecordingObserver();

    await tester.pumpWidget(
      MaterialApp(
        navigatorObservers: <NavigatorObserver>[observer],
        onGenerateRoute: (settings) {
          if (settings.name == AppRoutes.report(ownedId)) {
            return MaterialPageRoute<void>(
              settings: settings,
              builder: (_) => const Text('Report reader'),
            );
          }
          return MaterialPageRoute<void>(
            settings: settings,
            builder: (_) => NotificationScreen(
              viewModel: viewModel,
              session: const SessionState(
                isActive: true,
                scopedResourceIds: <String>{ownedId},
              ),
            ),
          );
        },
        initialRoute: AppRoutes.notifications,
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Laporan paper selesai dibuat.'), findsOneWidget);
    expect(find.text('1'), findsOneWidget);
    expect(find.byKey(const ValueKey('notification-notification-1')), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('notification-notification-1')));
    await tester.pumpAndSettle();

    expect(observer.lastRouteName, AppRoutes.report(ownedId));
    expect(find.text('Report reader'), findsOneWidget);
    expect((await repository.load()).single.isRead, isTrue);
  });
}
Map<String, Object?> _payload({
  String notificationId = 'notification-1',
  String eventType = 'daily_list_ready',
  String deepLink = '/today',
}) {
  return <String, Object?>{
    'notification_id': notificationId,
    'event_type': eventType,
    'title': eventType == 'report_ready'
        ? 'Laporan paper selesai dibuat.'
        : 'Daftar paper hari ini siap.',
    'body': 'Buka Cortex Research untuk melihat pembaruan.',
    'deep_link': deepLink,
    'correlation_id': 'correlation-1',
    'created_at': '2026-08-17T00:00:00Z',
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

class _RecordingNotificationRepository implements NotificationRepository {
  int persistCalls = 0;

  @override
  Future<List<NotificationEvent>> load() async => const <NotificationEvent>[];

  @override
  Future<bool> persistBeforePush(
    NotificationEvent event, {
    required bool pushSucceeds,
  }) async {
    persistCalls += 1;
    return true;
  }

  @override
  Future<void> markRead(String notificationId) async {}
}
