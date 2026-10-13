// Bagian dari core_workflow_repository.dart: notifikasi dan endpoint audit.

part of 'core_workflow_repository.dart';

extension CoreWorkflowNotifications on CoreWorkflowRepository {
  Future<CoreWorkflowResult<List<NotificationEvent>>>
  loadNotifications() async {
    final result = await _client.fetch<Object?>(
      ApiQuery<Object?>(
        path: '/v1/notifications',
        metadata: _metadataFactory(),
      ),
    );
    if (!result.isSuccess) return CoreWorkflowResult.failure(result.error);
    try {
      final items = requireJsonObject(result.value)['items'];
      if (items is! List) throw const FormatException();
      final notifications = <NotificationEvent>[];
      for (final raw in items) {
        final item = requireJsonObject(raw);
        final payload = <String, Object?>{};
        for (final key in const <String>[
          'id',
          'notification_id',
          'event_type',
          'title',
          'body',
          'deep_link',
          'correlation_id',
          'created_at',
          'resource_id',
          'age_hours',
          'is_expired',
          'paper_titles',
        ]) {
          if (item.containsKey(key)) payload[key] = item[key];
        }
        final parsed = NotificationEvent.tryParse(payload);
        if (parsed.isValid) {
          notifications.add(
            parsed.event!.copyWith(isRead: item['read_at'] != null),
          );
        }
      }
      return notifications.isEmpty
          ? CoreWorkflowResult<List<NotificationEvent>>.empty()
          : CoreWorkflowResult<List<NotificationEvent>>.ready(notifications);
    } on FormatException {
      return CoreWorkflowResult<List<NotificationEvent>>.failure(
        ApiError.fromStatusCode(500),
      );
    }
  }

  Future<CoreWorkflowResult<void>> markNotificationRead(
    String notificationId,
  ) async {
    if (!isUuidValue(notificationId)) {
      return CoreWorkflowResult<void>.failure(ApiError.fromStatusCode(422));
    }
    final result = await _client.send<Object?>(
      ApiCommand<Object?>(
        method: 'PATCH',
        path: '/v1/notifications/$notificationId',
        metadata: _metadataFactory(
          idempotencyKey: newIdempotencyKey('notification-read'),
        ),
      ),
    );
    return result.isSuccess
        ? CoreWorkflowResult<void>.ready(null)
        : CoreWorkflowResult<void>.failure(result.error);
  }

  Future<CoreWorkflowResult<List<AuditRecord>>> _loadAuditEndpoint(
    String path,
  ) async {
    final result = await _client.fetch<Object?>(
      ApiQuery<Object?>(path: path, metadata: _metadataFactory()),
    );
    if (!result.isSuccess) return CoreWorkflowResult.failure(result.error);
    try {
      if (result.value is! List) throw const FormatException();
      final values = (result.value! as List)
          .map((raw) {
            final item = requireJsonObject(raw);
            return AuditRecord(
              id: requireJsonUuid(item, 'id'),
              eventType: requireJsonString(item, 'event_type'),
              entityId: requireJsonUuidOrNull(item, 'entity_id'),
              reason: requireJsonStringOrNull(item, 'reason'),
              createdAt: requireJsonDateTimeUtc(item, 'created_at'),
            );
          })
          .toList(growable: false);
      return values.isEmpty
          ? CoreWorkflowResult<List<AuditRecord>>.empty()
          : CoreWorkflowResult<List<AuditRecord>>.ready(values);
    } on FormatException {
      return CoreWorkflowResult<List<AuditRecord>>.failure(
        ApiError.fromStatusCode(500),
      );
    }
  }
}
