// Tujuan: memverifikasi header, filter, kartu, empty state, paginasi, dan lencana.
// Seluruh skenario memakai data repository nyata tanpa nilai palsu.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/navigation/app_routes.dart';
import 'package:cortex_research_client/features/notifications/notification_badge.dart';
import 'package:cortex_research_client/features/notifications/notification_inbox_screen.dart';
import 'package:cortex_research_client/features/notifications/notification_models.dart';
import 'package:cortex_research_client/features/notifications/notification_repository.dart';
import 'support/fake_repositories.dart';
import 'support/theme_conformance.dart';

const _session = SessionState(isActive: true);

NotificationEvent _event({
  required String id,
  required NotificationEventType type,
  String title = 'Notification',
  String body = 'Notification body',
  String deepLink = '/today',
  bool isRead = false,
  int? ageHours,
  bool isExpired = false,
  List<String> paperTitles = const <String>[],
}) {
  return NotificationEvent(
    notificationId: id,
    eventType: type,
    title: title,
    body: body,
    deepLink: deepLink,
    correlationId: 'correlation-$id',
    createdAt: DateTime.utc(2026, 1, 15, 7),
    isRead: isRead,
    ageHours: ageHours,
    isExpired: isExpired,
    paperTitles: paperTitles,
  );
}

NotificationPage _page(
  List<NotificationEvent> items, {
  String? nextCursor,
  int? unreadCount,
}) {
  return NotificationPage(
    items: items,
    nextCursor: nextCursor,
    unreadCount: unreadCount ?? items.where((item) => !item.isRead).length,
  );
}

Widget _host(
  NotificationRepository repository, {
  List<NavigatorObserver> observers = const <NavigatorObserver>[],
  ValueChanged<NotificationEvent>? onDailyListRequested,
}) {
  return MaterialApp(
    navigatorObservers: observers,
    onGenerateRoute: (settings) {
      if (settings.name == AppRoutes.settings) {
        return MaterialPageRoute<void>(
          settings: settings,
          builder: (_) => const Text('Settings'),
        );
      }
      return MaterialPageRoute<void>(
        settings: settings,
        builder: (_) => NotificationInboxScreen(
          repository: repository,
          session: _session,
          onDailyListRequested: onDailyListRequested,
        ),
      );
    },
    initialRoute: AppRoutes.notifications,
  );
}

void main() {
  testWidgets('inbox renders on all six theme combinations', (tester) async {
    final repository = FakeNotificationRepository(
      initial: <NotificationEvent>[
        _event(
          id: 'inbox-daily',
          type: NotificationEventType.dailyListReady,
          title: 'Today offers are ready',
          ageHours: 3,
        ),
        _event(
          id: 'inbox-report',
          type: NotificationEventType.reportReady,
          title: 'Report ready',
        ),
        _event(
          id: 'inbox-failed',
          type: NotificationEventType.reportFailed,
          title: 'Report failed',
        ),
        _event(
          id: 'inbox-ai',
          type: NotificationEventType.inactivityPapersSelected,
          title: 'AI selected 3 papers for you',
          ageHours: 30,
          isExpired: true,
        ),
      ],
    );

    await pumpForAllThemes(
      tester,
      (context) =>
          NotificationInboxScreen(repository: repository, session: _session),
    );
  });

  testWidgets('inbox renders without overflow at large text scale', (
    tester,
  ) async {
    final repository = FakeNotificationRepository(
      initial: <NotificationEvent>[
        _event(
          id: 'inbox-daily',
          type: NotificationEventType.dailyListReady,
          title: 'Today offers are ready',
          ageHours: 3,
        ),
        _event(
          id: 'inbox-failed',
          type: NotificationEventType.reportFailed,
          title: 'Report failed',
        ),
      ],
    );

    await pumpForAllThemes(
      tester,
      (context) =>
          NotificationInboxScreen(repository: repository, session: _session),
      textScale: 1.3,
    );
  });

  testWidgets('empty state renders on all six theme combinations', (
    tester,
  ) async {
    final repository = FakeNotificationRepository();

    await pumpForAllThemes(
      tester,
      (context) =>
          NotificationInboxScreen(repository: repository, session: _session),
    );
  });

  testWidgets('header shows the server unread count', (tester) async {
    final repository = FakeNotificationRepository(
      initial: <NotificationEvent>[
        _event(id: 'one', type: NotificationEventType.dailyListReady),
        _event(id: 'two', type: NotificationEventType.dailyListReady),
        _event(
          id: 'three',
          type: NotificationEventType.dailyListReady,
          isRead: true,
        ),
      ],
    );

    await tester.pumpWidget(_host(repository));
    await tester.pumpAndSettle();

    expect(find.text('Unread · 2'), findsOneWidget);
    expect(find.byKey(const ValueKey('notification-mark-all-read')), findsOne);
  });

  testWidgets('unread filter hides notifications already read', (tester) async {
    final repository = FakeNotificationRepository(
      initial: <NotificationEvent>[
        _event(id: 'unread-one', type: NotificationEventType.dailyListReady),
        _event(
          id: 'read-one',
          type: NotificationEventType.dailyListReady,
          isRead: true,
        ),
      ],
    );

    await tester.pumpWidget(_host(repository));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('notification-read-one')), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('notification-filter-unread')));
    await tester.pumpAndSettle();

    expect(
      find.byKey(const ValueKey('notification-unread-one')),
      findsOneWidget,
    );
    expect(find.byKey(const ValueKey('notification-read-one')), findsNothing);
  });

  testWidgets('mark all read calls the repository and clears unread', (
    tester,
  ) async {
    final inner = FakeNotificationRepository(
      initial: <NotificationEvent>[
        _event(id: 'one', type: NotificationEventType.dailyListReady),
        _event(id: 'two', type: NotificationEventType.reportReady),
      ],
    );
    final repository = _RecordingRepository(inner);

    await tester.pumpWidget(_host(repository));
    await tester.pumpAndSettle();
    expect(find.text('Unread · 2'), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('notification-mark-all-read')));
    await tester.pumpAndSettle();

    expect(repository.markAllReadCalls, 1);
    expect(find.text('Unread · 0'), findsOneWidget);
    expect(
      find.byKey(const ValueKey('notification-mark-all-read')),
      findsNothing,
    );
  });

  testWidgets('mark all read syncs the shell badge controller', (tester) async {
    final repository = FakeNotificationRepository(
      initial: <NotificationEvent>[
        _event(id: 'one', type: NotificationEventType.dailyListReady),
        _event(id: 'two', type: NotificationEventType.reportReady),
      ],
    );
    final controller = NotificationBadgeController(repository: repository);
    addTearDown(controller.dispose);
    await controller.refresh();
    expect(controller.unreadCount, 2);

    await tester.pumpWidget(
      MaterialApp(
        home: NotificationBadgeScope(
          controller: controller,
          child: NotificationInboxScreen(
            repository: repository,
            session: _session,
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const ValueKey('notification-mark-all-read')));
    await tester.pumpAndSettle();

    expect(controller.unreadCount, 0);
    expect(controller.hasUnread, isFalse);
  });

  testWidgets('each notification type shows its real action and status', (
    tester,
  ) async {
    final repository = FakeNotificationRepository(
      initial: <NotificationEvent>[
        _event(
          id: 'daily',
          type: NotificationEventType.dailyListReady,
          title: 'Today offers are ready',
          ageHours: 3,
        ),
        _event(
          id: 'report',
          type: NotificationEventType.reportReady,
          title: 'Report ready',
        ),
        _event(
          id: 'failed',
          type: NotificationEventType.reportFailed,
          title: 'Report failed',
        ),
        _event(
          id: 'ai',
          type: NotificationEventType.inactivityPapersSelected,
          title: 'AI selected 3 papers for you',
          ageHours: 30,
          isExpired: true,
        ),
      ],
    );

    await tester.pumpWidget(_host(repository));
    await tester.pumpAndSettle();

    expect(find.text('Open · 21 h left'), findsOneWidget);
    expect(find.text('Open report'), findsOneWidget);
    expect(find.text('Retry in Activity'), findsOneWidget);
    expect(find.text('Daily list is read-only'), findsOneWidget);
    expect(find.byKey(const ValueKey('notification-daily')), findsOneWidget);
    expect(find.byKey(const ValueKey('notification-report')), findsOneWidget);
    expect(find.byKey(const ValueKey('notification-failed')), findsOneWidget);
    expect(find.byKey(const ValueKey('notification-ai')), findsOneWidget);
  });

  testWidgets('empty state links to notification settings', (tester) async {
    final repository = FakeNotificationRepository();
    final observer = _RecordingObserver();

    await tester.pumpWidget(
      _host(repository, observers: <NavigatorObserver>[observer]),
    );
    await tester.pumpAndSettle();

    expect(find.text('You are all caught up'), findsOneWidget);
    expect(find.text('Notification settings'), findsOneWidget);

    await tester.tap(find.text('Notification settings'));
    await tester.pumpAndSettle();

    expect(observer.lastRouteName, AppRoutes.settings);
    expect(find.text('Settings'), findsOneWidget);
  });

  testWidgets('load more appends the next page without duplicates', (
    tester,
  ) async {
    final shared = _event(
      id: 'shared',
      type: NotificationEventType.dailyListReady,
    );
    final fresh = _event(id: 'fresh', type: NotificationEventType.reportReady);
    final repository = _OverlapRepository(
      first: _page(<NotificationEvent>[shared], nextCursor: 'next'),
      second: _page(<NotificationEvent>[shared, fresh]),
    );

    await tester.pumpWidget(_host(repository));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('notification-shared')), findsOneWidget);
    expect(find.byKey(const ValueKey('notification-fresh')), findsNothing);

    await tester.tap(find.byKey(const ValueKey('notification-load-more')));
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('notification-shared')), findsOneWidget);
    expect(find.byKey(const ValueKey('notification-fresh')), findsOneWidget);
    expect(find.byKey(const ValueKey('notification-load-more')), findsNothing);
  });
}

class _RecordingRepository implements NotificationRepository {
  _RecordingRepository(this._inner);

  final NotificationRepository _inner;
  int markAllReadCalls = 0;
  final List<String> markReadCalls = <String>[];

  @override
  Future<List<NotificationEvent>> load() => _inner.load();

  @override
  Future<NotificationPage> loadPage({String? cursor, int pageSize = 25}) =>
      _inner.loadPage(cursor: cursor, pageSize: pageSize);

  @override
  Future<bool> persistBeforePush(
    NotificationEvent event, {
    required bool pushSucceeds,
  }) => _inner.persistBeforePush(event, pushSucceeds: pushSucceeds);

  @override
  Future<void> markRead(String notificationId) {
    markReadCalls.add(notificationId);
    return _inner.markRead(notificationId);
  }

  @override
  Future<int> markAllRead() {
    markAllReadCalls += 1;
    return _inner.markAllRead();
  }
}

class _OverlapRepository implements NotificationRepository {
  _OverlapRepository({required this.first, required this.second});

  final NotificationPage first;
  final NotificationPage second;

  @override
  Future<List<NotificationEvent>> load() async => first.items;

  @override
  Future<NotificationPage> loadPage({String? cursor, int pageSize = 25}) async {
    return cursor == null ? first : second;
  }

  @override
  Future<bool> persistBeforePush(
    NotificationEvent event, {
    required bool pushSucceeds,
  }) async => false;

  @override
  Future<void> markRead(String notificationId) async {}

  @override
  Future<int> markAllRead() async => 0;
}

class _RecordingObserver extends NavigatorObserver {
  String? lastRouteName;

  @override
  void didPush(Route<dynamic> route, Route<dynamic>? previousRoute) {
    lastRouteName = route.settings.name;
    super.didPush(route, previousRoute);
  }
}
