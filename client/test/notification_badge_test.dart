// Purpose: verify the shell unread badge is filled from the real Core inbox.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/navigation/app_routes.dart';
import 'package:cortex_research_client/core/widgets/primary_navigation_shell.dart';
import 'package:cortex_research_client/features/notifications/core_notification_repository.dart';
import 'package:cortex_research_client/features/notifications/notification_badge.dart';
import 'support/fake_core_api_client.dart';
import 'support/notification_fixtures.dart';

void main() {
  testWidgets('shell bell badge follows the unread inbox count', (
    tester,
  ) async {
    const firstId = '66666666-6666-6666-6666-666666666666';
    const secondId = '77777777-7777-7777-7777-777777777777';
    const readAt = '2026-08-17T01:00:00Z';
    final client = FakeCoreApiClient()
      ..respondWith<Object?>(
        '/v1/notifications?page_size=25',
        ApiResult<Object?>.success(<String, Object?>{
          'items': <Object?>[
            backendNotificationItem(
              id: firstId,
              eventType: 'daily_list_ready',
              title: 'Daftar paper hari ini siap.',
              body: 'Buka Cortex Research untuk melihat pembaruan.',
              deepLink: '/daily-lists/2026-02-01',
            ),
            backendNotificationItem(
              id: secondId,
              eventType: 'daily_list_ready',
              title: 'Daftar paper kemarin siap.',
              body: 'Buka Cortex Research untuk melihat pembaruan.',
              deepLink: '/daily-lists/2026-01-31',
              readAt: readAt,
            ),
          ],
          'next_cursor': null,
          'unread_count': 1,
        }),
      );
    final repository = CoreNotificationRepository(
      client: client,
      metadataFactory: notificationMetadata,
    );
    final controller = NotificationBadgeController(repository: repository);
    addTearDown(controller.dispose);

    await controller.refresh();
    expect(controller.unreadCount, 1);
    expect(controller.hasUnread, isTrue);

    await tester.pumpWidget(
      MaterialApp(
        home: PrimaryNavigationShell(
          currentPath: AppRoutes.today,
          onNotificationsRequested: () {},
          notificationBadge: controller,
          tabs: <Widget>[
            Scaffold(
              appBar: PrimaryTopBar(
                title: const Text('Today'),
                onNotificationsRequested: () {},
              ),
              body: const SizedBox.shrink(),
            ),
            const SizedBox.shrink(),
            const SizedBox.shrink(),
            const SizedBox.shrink(),
          ],
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(
      find.byKey(const ValueKey('notification-unread-badge')),
      findsOneWidget,
    );

    client.respondWith<Object?>(
      '/v1/notifications?page_size=25',
      ApiResult<Object?>.success(<String, Object?>{
        'items': <Object?>[
          backendNotificationItem(
            id: firstId,
            eventType: 'daily_list_ready',
            title: 'Daftar paper hari ini siap.',
            body: 'Buka Cortex Research untuk melihat pembaruan.',
            deepLink: '/daily-lists/2026-02-01',
            readAt: readAt,
          ),
          backendNotificationItem(
            id: secondId,
            eventType: 'daily_list_ready',
            title: 'Daftar paper kemarin siap.',
            body: 'Buka Cortex Research untuk melihat pembaruan.',
            deepLink: '/daily-lists/2026-01-31',
            readAt: readAt,
          ),
        ],
        'next_cursor': null,
        'unread_count': 0,
      }),
    );
    await controller.refresh();
    await tester.pump();

    expect(controller.unreadCount, 0);
    expect(
      find.byKey(const ValueKey('notification-unread-badge')),
      findsNothing,
    );
  });

  test(
    'badge controller tracks failed and empty inbox reads accurately',
    () async {
      const firstId = '99999999-9999-9999-9999-999999999999';
      final client = FakeCoreApiClient()
        ..respondWith<Object?>(
          '/v1/notifications?page_size=25',
          ApiResult<Object?>.success(<String, Object?>{
            'items': <Object?>[
              backendNotificationItem(
                id: firstId,
                eventType: 'daily_list_ready',
                title: 'Daftar paper siap.',
                body: 'Buka Cortex Research untuk melihat pembaruan.',
                deepLink: '/daily-lists/2026-02-01',
              ),
            ],
            'next_cursor': null,
            'unread_count': 1,
          }),
        );
      final repository = CoreNotificationRepository(
        client: client,
        metadataFactory: notificationMetadata,
      );
      final controller = NotificationBadgeController(repository: repository);
      addTearDown(controller.dispose);

      await controller.refresh();
      expect(controller.unreadCount, 1);

      client.respondWith<Object?>(
        '/v1/notifications?page_size=25',
        ApiResult<Object?>.failure(ApiError.fromStatusCode(503)),
      );
      await controller.refresh();
      expect(controller.unreadCount, 1);

      client.respondWith<Object?>(
        '/v1/notifications?page_size=25',
        ApiResult<Object?>.success(<String, Object?>{
          'items': <Object?>[],
          'next_cursor': null,
          'unread_count': 0,
        }),
      );
      await controller.refresh();
      expect(controller.unreadCount, 0);
      expect(controller.hasUnread, isFalse);
    },
  );
}
