// Tujuan: memverifikasi cursor inbox dan kegagalan operasi mark-all.

import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/features/notifications/core_notification_repository.dart';
import 'package:cortex_research_client/features/notifications/notification_repository.dart';
import 'support/fake_core_api_client.dart';

void main() {
  const firstPath = '/v1/notifications?page_size=25';
  const secondPath = '/v1/notifications?page_size=25&cursor=next-page';

  Map<String, Object?> notification(String id) => <String, Object?>{
    'id': id,
    'event_type': 'report_ready',
    'title': 'Report ready',
    'body': 'Your report is ready.',
    'deep_link': '/today',
    'correlation_id': 'correlation-$id',
    'created_at': '2026-10-13T10:00:00Z',
    'read_at': null,
  };

  test('loads inbox pages while retaining the server unread total', () async {
    final client = FakeCoreApiClient()
      ..respondWith<Object?>(
        firstPath,
        ApiResult<Object?>.success(<String, Object?>{
          'items': <Object?>[notification('first')],
          'next_cursor': 'next-page',
          'unread_count': 31,
        }),
      )
      ..respondWith<Object?>(
        secondPath,
        ApiResult<Object?>.success(<String, Object?>{
          'items': <Object?>[notification('second')],
          'next_cursor': null,
          'unread_count': 31,
        }),
      );
    final repository = CoreNotificationRepository(
      client: client,
      metadataFactory: ({String? idempotencyKey}) =>
          const ApiRequestMetadata(correlationId: 'notification-test'),
    );

    final first = await repository.loadPage();
    final second = await repository.loadPage(cursor: first.nextCursor);

    expect(first.items.single.notificationId, 'first');
    expect(first.nextCursor, 'next-page');
    expect(first.unreadCount, 31);
    expect(second.items.single.notificationId, 'second');
    expect(client.requests.map((request) => request.path), <String>[
      firstPath,
      secondPath,
    ]);
  });

  test('surfaces mark-all failures to the caller', () async {
    final client = FakeCoreApiClient()
      ..respondWith<Object?>(
        '/v1/notifications/read-all',
        ApiResult<Object?>.failure(ApiError.fromStatusCode(503)),
      );
    final repository = CoreNotificationRepository(
      client: client,
      metadataFactory: ({String? idempotencyKey}) => ApiRequestMetadata(
        correlationId: 'notification-test',
        idempotencyKey: idempotencyKey,
      ),
    );

    await expectLater(
      repository.markAllRead(),
      throwsA(isA<NotificationRepositoryException>()),
    );
  });
}
