// Purpose: verify T08 inbox persistence, payload privacy, and safe deeplink routing.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/navigation/app_routes.dart';
import 'package:cortex_research_client/features/notifications/core_notification_repository.dart';
import 'package:cortex_research_client/features/notifications/notification_deeplink.dart';
import 'package:cortex_research_client/features/notifications/notification_handler.dart';
import 'package:cortex_research_client/features/notifications/notification_inbox_screen.dart';
import 'package:cortex_research_client/features/notifications/notification_models.dart';
import 'package:cortex_research_client/features/notifications/notification_repository.dart';
import 'support/fake_core_api_client.dart';
import 'support/fake_repositories.dart';
import 'support/notification_fixtures.dart';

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

    final nestedForbidden = await handler.handle({
      ..._payload(deepLink: '/today'),
      'metadata': <String, Object?>{
        'tenant_id': 'cross-tenant-secret',
        'raw_signal': <String, Object?>{'private': 'payload'},
      },
    }, pushSucceeds: false);
    final unknownField = await handler.handle({
      ..._payload(notificationId: 'notification-unknown'),
      'unexpected_field': 'must not be persisted',
    }, pushSucceeds: false);

    expect(nestedForbidden.isValid, isFalse);
    expect(unknownField.isValid, isFalse);
    expect(repository.persistCalls, 0);
  });

  test('inbox persists before failed push and deduplicates event id', () async {
    final repository = FakeNotificationRepository();
    final event = NotificationEvent.tryParse(
      _payload(deepLink: '/today'),
    ).event!;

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
    expect(
      parser.parse('/library?source=autonomous')?.routeName,
      AppRoutes.library,
    );
    expect(
      parser.parse('/daily-lists/2026-09-20')?.routeName,
      AppRoutes.dailyListHistory('2026-09-20'),
    );
  });

  testWidgets('inbox renders notification and routes valid deep link', (
    tester,
  ) async {
    final client = FakeCoreApiClient()
      ..respondWith<Object?>(
        '/v1/notifications?page_size=25',
        ApiResult<Object?>.success(<String, Object?>{
          'items': <Object?>[
            _payload(
              notificationId: ownedId,
              eventType: 'report_ready',
              deepLink: '/reports/$ownedId',
            ),
          ],
          'next_cursor': null,
          'unread_count': 1,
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
            builder: (_) => NotificationInboxScreen(
              repository: repository,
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
    expect(find.byKey(ValueKey('notification-$ownedId')), findsOneWidget);
    expect(
      find.byKey(ValueKey('notification-unread-$ownedId')),
      findsOneWidget,
    );

    await tester.tap(find.byKey(ValueKey('notification-open-$ownedId')));
    await tester.pumpAndSettle();

    expect(observer.lastRouteName, AppRoutes.report(ownedId));
    expect(find.text('Report reader'), findsOneWidget);
    final markRead = client.requests.last;
    expect(markRead.method, 'PATCH');
    expect(markRead.path, '/v1/notifications/$ownedId');
  });

  testWidgets('inbox distinguishes empty and failed loads with recovery', (
    tester,
  ) async {
    final client = FakeCoreApiClient()
      ..respondWith<Object?>(
        '/v1/notifications?page_size=25',
        ApiResult<Object?>.success(<String, Object?>{
          'items': <Object?>[],
          'next_cursor': null,
          'unread_count': 0,
        }),
      );
    final repository = CoreNotificationRepository(
      client: client,
      metadataFactory: notificationMetadata,
    );

    await tester.pumpWidget(
      MaterialApp(
        home: NotificationInboxScreen(
          repository: repository,
          session: const SessionState(isActive: true),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('You are all caught up'), findsOneWidget);

    client.respondWith<Object?>(
      '/v1/notifications?page_size=25',
      ApiResult<Object?>.failure(ApiError.fromStatusCode(503)),
    );
    await tester.drag(find.byType(ListView), const Offset(0, 300));
    await tester.pumpAndSettle();
    expect(find.text('Notifications unavailable'), findsOneWidget);
    expect(find.text('Try again'), findsOneWidget);
  });

  test('payload parsing recognizes read_at and is_read flags', () {
    final unread = NotificationEvent.tryParse(_payload()).event!;
    expect(unread.isRead, isFalse);
    expect(unread.readAt, isNull);

    final readWithTimestamp = NotificationEvent.tryParse({
      ..._payload(),
      'read_at': '2026-09-22T10:30:00Z',
    }).event!;
    expect(readWithTimestamp.isRead, isTrue);
    expect(readWithTimestamp.readAt, DateTime.utc(2026, 9, 22, 10, 30, 0));

    final readWithFlag = NotificationEvent.tryParse({
      ..._payload(),
      'is_read': true,
    }).event!;
    expect(readWithFlag.isRead, isTrue);
  });

  test(
    'CoreNotificationRepository parses read_at from backend into isRead=true',
    () async {
      final client = FakeCoreApiClient();
      client.respondWith(
        '/v1/notifications?page_size=25',
        ApiResult.success({
          'items': [
            {
              ..._payload(notificationId: 'server-notif-1'),
              'read_at': '2026-09-22T12:00:00Z',
            },
            {..._payload(notificationId: 'server-notif-2'), 'read_at': null},
          ],
          'next_cursor': null,
          'unread_count': 1,
        }),
      );
      final repo = CoreNotificationRepository(
        client: client,
        metadataFactory: ({idempotencyKey}) =>
            const ApiRequestMetadata(correlationId: 'corr-1'),
      );
      final events = await repo.load();
      expect(events, hasLength(2));
      expect(events[0].notificationId, 'server-notif-1');
      expect(events[0].isRead, isTrue);
      expect(events[0].readAt, DateTime.utc(2026, 9, 22, 12, 0, 0));

      expect(events[1].notificationId, 'server-notif-2');
      expect(events[1].isRead, isFalse);
      expect(events[1].readAt, isNull);
    },
  );

  test(
    'autonomous summary events parse both autonomous_summary_ready and daily_summary',
    () {
      final event1 = NotificationEvent.tryParse(
        _payload(eventType: 'autonomous_summary_ready'),
      ).event!;
      expect(event1.eventType, NotificationEventType.autonomousSummaryReady);

      final event2 = NotificationEvent.tryParse(
        _payload(eventType: 'daily_summary'),
      ).event!;
      expect(event2.eventType, NotificationEventType.autonomousSummaryReady);
    },
  );

  test('autonomous summary with report deeplink routes to report screen', () {
    final authorizer = NotificationDeepLinkAuthorizer();
    const session = SessionState(
      isActive: true,
      scopedResourceIds: <String>{ownedId},
    );

    final decision = authorizer.authorize('/reports/$ownedId', session);
    expect(decision.isAllowed, isTrue);
    expect(decision.routeName, AppRoutes.report(ownedId));
    expect(decision.resourceId, ownedId);
  });

  test('parser accepts the three formerly rejected event types', () {
    final complete = NotificationEvent.tryParse(
      _payload(eventType: 'report_complete', deepLink: '/reports/$ownedId'),
    ).event!;
    final failed = NotificationEvent.tryParse(
      _payload(eventType: 'report_failed', deepLink: '/papers/2601.00002'),
    ).event!;
    final inactivity = NotificationEvent.tryParse({
      ..._payload(
        eventType: 'inactivity_papers_selected',
        deepLink: '/daily-lists/2026-02-01',
      ),
      'age_hours': 3,
      'is_expired': false,
      'paper_titles': <String>['Judul Satu', 'Judul Dua'],
    }).event!;

    expect(complete.eventType, NotificationEventType.reportComplete);
    expect(failed.eventType, NotificationEventType.reportFailed);
    expect(
      inactivity.eventType,
      NotificationEventType.inactivityPapersSelected,
    );
    expect(inactivity.ageHours, 3);
    expect(inactivity.isExpired, isFalse);
    expect(inactivity.paperTitles, <String>['Judul Satu', 'Judul Dua']);
    expect(inactivity.isDailyListEvent, isTrue);
    expect(complete.isDailyListEvent, isFalse);
  });

  test('handler routes daily-list events by the 24-hour age metadata', () {
    final handler = NotificationHandler(
      repository: _RecordingNotificationRepository(),
    );
    const session = SessionState(isActive: true);

    final fresh = NotificationEvent.tryParse({
      ..._payload(deepLink: '/daily-lists/2026-02-01'),
      'age_hours': 4,
      'is_expired': false,
    }).event!;
    final stale = NotificationEvent.tryParse({
      ..._payload(deepLink: '/daily-lists/2026-01-31'),
      'age_hours': 30,
      'is_expired': true,
    }).event!;

    expect(handler.authorize(fresh, session).routeName, AppRoutes.today);
    expect(
      handler.authorize(stale, session).routeName,
      AppRoutes.dailyListHistory('2026-01-31'),
    );
  });

  testWidgets('inbox renders the three formerly rejected events', (
    tester,
  ) async {
    const completeId = '33333333-3333-3333-3333-333333333333';
    const failedId = '44444444-4444-4444-4444-444444444444';
    const inactivityId = '55555555-5555-5555-5555-555555555555';
    final client = FakeCoreApiClient()
      ..respondWith<Object?>(
        '/v1/notifications?page_size=25',
        ApiResult<Object?>.success(<String, Object?>{
          'items': <Object?>[
            backendNotificationItem(
              id: completeId,
              eventType: 'report_complete',
              title: 'Laporan selesai',
              body: 'Laporan paper selesai dibuat.',
              deepLink: '/reports/$ownedId',
            ),
            backendNotificationItem(
              id: failedId,
              eventType: 'report_failed',
              title: 'Pembuatan laporan gagal',
              body: 'Pembuatan laporan gagal, silakan coba lagi.',
              deepLink: '/papers/2601.00002',
            ),
            backendNotificationItem(
              id: inactivityId,
              eventType: 'inactivity_papers_selected',
              title: 'Paper pilihan AI',
              body: 'Empat paper dipilih untuk Anda.',
              deepLink: '/daily-lists/2026-02-01',
              paperTitles: const <String>['Judul Satu', 'Judul Dua'],
            ),
          ],
          'next_cursor': null,
          'unread_count': 3,
        }),
      );
    final repository = CoreNotificationRepository(
      client: client,
      metadataFactory: notificationMetadata,
    );

    await tester.pumpWidget(
      MaterialApp(
        home: NotificationInboxScreen(
          repository: repository,
          session: const SessionState(
            isActive: true,
            scopedResourceIds: <String>{ownedId},
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(
      find.byKey(const ValueKey('notification-$completeId')),
      findsOneWidget,
    );
    expect(
      find.byKey(const ValueKey('notification-$failedId')),
      findsOneWidget,
    );
    expect(
      find.byKey(const ValueKey('notification-$inactivityId')),
      findsOneWidget,
    );
    expect(find.text('Laporan selesai'), findsOneWidget);
    expect(find.text('Pembuatan laporan gagal'), findsOneWidget);
    expect(find.text('Paper pilihan AI'), findsOneWidget);
    expect(find.text('Judul Satu'), findsOneWidget);
    expect(find.text('Judul Dua'), findsOneWidget);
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
  Future<NotificationPage> loadPage({
    String? cursor,
    int pageSize = 25,
  }) async => const NotificationPage(
    items: <NotificationEvent>[],
    nextCursor: null,
    unreadCount: 0,
  );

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

  @override
  Future<int> markAllRead() async => 0;
}
