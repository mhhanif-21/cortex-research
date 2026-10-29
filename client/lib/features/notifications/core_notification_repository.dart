// Purpose: membuka seam notifikasi Core terautentikasi tanpa membuat inbox palsu di aplikasi produksi.
// Pengiriman notifikasi dan persistensi lokal durable tetap urusan rilis lanjutan; muatan cacat atau tak didukung dibuang.

import '../../core/api/api_models.dart';
import '../../core/api/core_api_client.dart';
import '../../core/api/request_ids.dart';
import 'notification_models.dart';
import 'notification_repository.dart';

typedef NotificationRequestMetadataFactory =
    ApiRequestMetadata Function({String? idempotencyKey});

class CoreNotificationRepository implements NotificationRepository {
  CoreNotificationRepository({
    required CoreApiClient client,
    required NotificationRequestMetadataFactory metadataFactory,
  }) : _client = client,
       _metadataFactory = metadataFactory;

  final CoreApiClient _client;
  final NotificationRequestMetadataFactory _metadataFactory;

  @override
  Future<List<NotificationEvent>> load() async {
    return (await loadPage()).items;
  }

  @override
  Future<NotificationPage> loadPage({String? cursor, int pageSize = 25}) async {
    if (pageSize < 1 || pageSize > 100) {
      throw const NotificationRepositoryException('Invalid inbox page size.');
    }
    final query = <String, String>{'page_size': '$pageSize'};
    if (cursor != null && cursor.isNotEmpty) query['cursor'] = cursor;
    final path = Uri(
      path: '/v1/notifications',
      queryParameters: query,
    ).toString();
    final result = await _client.fetch<Object?>(
      ApiQuery<Object?>(path: path, metadata: _metadataFactory()),
    );
    if (!result.isSuccess || result.value == null) {
      throw NotificationRepositoryException(
        result.error?.message ?? 'Notifications could not be loaded.',
      );
    }
    if (result.value is! Map) {
      throw const NotificationRepositoryException('Invalid inbox response.');
    }
    final payload = (result.value as Map).cast<Object?, Object?>();
    final rawItems = payload['items'];
    final nextCursor = payload['next_cursor'];
    final unreadCount = payload['unread_count'];
    if (rawItems is! List ||
        (nextCursor != null && nextCursor is! String) ||
        unreadCount is! int) {
      throw const NotificationRepositoryException('Invalid inbox response.');
    }
    final events = <NotificationEvent>[];
    for (final item in rawItems) {
      final event = _parse(item);
      if (event == null) {
        throw const NotificationRepositoryException('Invalid inbox item.');
      }
      events.add(event);
    }
    return NotificationPage(
      items: List<NotificationEvent>.unmodifiable(events),
      nextCursor: nextCursor as String?,
      unreadCount: unreadCount,
    );
  }

  @override
  Future<bool> persistBeforePush(
    NotificationEvent event, {
    required bool pushSucceeds,
  }) async {
    // Core owns notification persistence. The client must not report a local
    // insert when there is no durable local inbox implementation yet.
    return false;
  }

  @override
  Future<void> markRead(String notificationId) async {
    if (notificationId.trim().isEmpty) return;
    final result = await _client.send<Object?>(
      ApiCommand<Object?>(
        method: 'PATCH',
        path: '/v1/notifications/${Uri.encodeComponent(notificationId)}',
        metadata: _metadataFactory(
          idempotencyKey: newIdempotencyKey('notification-read'),
        ),
        body: <String, Object?>{
          'read_at': DateTime.now().toUtc().toIso8601String(),
        },
      ),
    );
    if (!result.isSuccess) {
      throw NotificationRepositoryException(
        result.error?.message ?? 'Notification could not be marked read.',
      );
    }
  }

  @override
  Future<int> markAllRead() async {
    final result = await _client.send<Object?>(
      ApiCommand<Object?>(
        method: 'POST',
        path: '/v1/notifications/read-all',
        metadata: _metadataFactory(
          idempotencyKey: newIdempotencyKey('notification-read-all'),
        ),
      ),
    );
    if (!result.isSuccess || result.value is! Map) {
      throw NotificationRepositoryException(
        result.error?.message ?? 'Notifications could not be marked read.',
      );
    }
    final unreadCount = (result.value as Map)['unread_count'];
    if (unreadCount is! int) {
      throw const NotificationRepositoryException(
        'Invalid bulk-read response.',
      );
    }
    return unreadCount;
  }

  static NotificationEvent? _parse(Object? payload) {
    if (payload is! Map) return null;
    final selected = <String, Object?>{};
    const allowed = <String>{
      'id',
      'notification_id',
      'event_type',
      'title',
      'body',
      'deep_link',
      'correlation_id',
      'created_at',
      'resource_id',
      'read_at',
      'is_read',
      'age_hours',
      'is_expired',
      'paper_titles',
      'skipped_paper_titles',
      'daily_list_can_select',
      'selection_expires_at',
    };
    for (final entry in payload.entries) {
      if (entry.key is String && allowed.contains(entry.key)) {
        selected[entry.key as String] = entry.value;
      }
    }
    final parsed = NotificationEvent.tryParse(selected);
    if (!parsed.isValid) return null;
    return parsed.event;
  }
}
