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
    final result = await _client.fetch<Object?>(
      ApiQuery<Object?>(
        path: '/v1/notifications',
        metadata: _metadataFactory(),
      ),
    );
    if (!result.isSuccess || result.value == null) {
      return const <NotificationEvent>[];
    }
    final items = _items(result.value);
    final events = <NotificationEvent>[];
    for (final item in items) {
      final event = _parse(item);
      if (event != null) events.add(event);
    }
    return List<NotificationEvent>.unmodifiable(events);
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
    await _client.send<Object?>(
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
  }

  static List<Object?> _items(Object? payload) {
    if (payload is List) return payload.cast<Object?>();
    if (payload is Map && payload['items'] is List) {
      return (payload['items'] as List).cast<Object?>();
    }
    return const <Object?>[];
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
