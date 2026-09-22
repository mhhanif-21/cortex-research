// Purpose: define the privacy-safe notification event and inbox state boundary.
// Upstream: UI-NOTIF-001 and FR-NOTIF-001..003.

import 'package:flutter/foundation.dart';

enum NotificationEventType {
  dailyListReady,
  dailyReminder,
  reportReady,
  autonomousSummaryReady,
  accessRevoked,
  exportReady,
}

NotificationEventType? _parseEventType(String value) {
  switch (value) {
    case 'daily_list_ready':
      return NotificationEventType.dailyListReady;
    case 'daily_reminder':
      return NotificationEventType.dailyReminder;
    case 'report_ready':
      return NotificationEventType.reportReady;
    case 'autonomous_summary_ready':
    case 'daily_summary':
      return NotificationEventType.autonomousSummaryReady;
    case 'access_revoked':
      return NotificationEventType.accessRevoked;
    case 'export_ready':
      return NotificationEventType.exportReady;
  }
  return null;
}

class NotificationEvent {
  const NotificationEvent({
    required this.notificationId,
    required this.eventType,
    required this.title,
    required this.body,
    required this.deepLink,
    required this.correlationId,
    required this.createdAt,
    this.resourceId,
    this.isRead = false,
    this.pushFailed = false,
    this.readAt,
  });

  final String notificationId;
  final NotificationEventType eventType;
  final String title;
  final String body;
  final String deepLink;
  final String correlationId;
  final DateTime createdAt;
  final String? resourceId;
  final bool isRead;
  final bool pushFailed;
  final DateTime? readAt;

  NotificationEvent copyWith({
    bool? isRead,
    bool? pushFailed,
    DateTime? readAt,
  }) {
    return NotificationEvent(
      notificationId: notificationId,
      eventType: eventType,
      title: title,
      body: body,
      deepLink: deepLink,
      correlationId: correlationId,
      createdAt: createdAt,
      resourceId: resourceId,
      isRead: isRead ?? this.isRead,
      pushFailed: pushFailed ?? this.pushFailed,
      readAt: readAt ?? this.readAt,
    );
  }

  static const Set<String> _forbiddenKeys = <String>{
    'report_content',
    'raw_signal',
    'prompt',
    'token',
    'access_token',
    'tenant_id',
    'workspace_id',
    'cross_tenant_metadata',
  };

  static const Set<String> _allowedKeys = <String>{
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
  };

  static bool _containsForbiddenKey(Object? value) {
    if (value is Map<Object?, Object?>) {
      for (final entry in value.entries) {
        final key = entry.key;
        if (key is String && _forbiddenKeys.contains(key.toLowerCase())) {
          return true;
        }
        if (_containsForbiddenKey(entry.value)) return true;
      }
    }
    if (value is Iterable<Object?>) {
      for (final item in value) {
        if (_containsForbiddenKey(item)) return true;
      }
    }
    return false;
  }

  static NotificationPayloadResult tryParse(Map<String, Object?> payload) {
    final unknownKeys = payload.keys
        .where((key) => !_allowedKeys.contains(key))
        .toList(growable: false);
    if (unknownKeys.isNotEmpty || _containsForbiddenKey(payload)) {
      return NotificationPayloadResult.invalid(
        'payload contains forbidden or unknown fields',
      );
    }

    String? stringValue(String key) {
      final value = payload[key];
      return value is String && value.trim().isNotEmpty ? value.trim() : null;
    }

    final notificationId = stringValue('notification_id');
    final eventTypeValue = stringValue('event_type');
    final title = stringValue('title');
    final body = stringValue('body');
    final deepLink = stringValue('deep_link');
    final correlationId = stringValue('correlation_id');
    if ([notificationId, eventTypeValue, title, body, deepLink, correlationId]
        .contains(null)) {
      return NotificationPayloadResult.invalid('required field is missing');
    }

    final eventType = _parseEventType(eventTypeValue!);
    if (eventType == null) {
      return NotificationPayloadResult.invalid('event type is not allowlisted');
    }
    final createdAtValue = payload['created_at'];
    final createdAt = createdAtValue is String
        ? DateTime.tryParse(createdAtValue)
        : null;

    final readAtValue = payload['read_at'];
    final readAt = readAtValue is String
        ? DateTime.tryParse(readAtValue)
        : (readAtValue is DateTime ? readAtValue : null);
    final isReadExplicit = payload['is_read'] == true;
    final isRead = isReadExplicit ||
        readAt != null ||
        (readAtValue != null &&
            readAtValue.toString().trim().isNotEmpty &&
            readAtValue.toString().trim() != 'null');

    return NotificationPayloadResult.valid(
      NotificationEvent(
        notificationId: notificationId!,
        eventType: eventType,
        title: title!,
        body: body!,
        deepLink: deepLink!,
        correlationId: correlationId!,
        createdAt: createdAt ?? DateTime.fromMillisecondsSinceEpoch(0),
        resourceId: stringValue('resource_id'),
        isRead: isRead,
        readAt: readAt,
      ),
    );
  }
}

class NotificationPayloadResult {
  const NotificationPayloadResult._({
    required this.event,
    required this.error,
  });

  const NotificationPayloadResult.valid(NotificationEvent event)
      : this._(event: event, error: null);

  const NotificationPayloadResult.invalid(String error)
      : this._(event: null, error: error);

  final NotificationEvent? event;
  final String? error;

  bool get isValid => event != null;
}

@immutable
class NotificationInboxState {
  const NotificationInboxState({
    this.notifications = const <NotificationEvent>[],
    this.isLoading = false,
    this.message = '',
  });

  final List<NotificationEvent> notifications;
  final bool isLoading;
  final String message;

  int get unreadCount => notifications.where((item) => !item.isRead).length;

  NotificationInboxState copyWith({
    List<NotificationEvent>? notifications,
    bool? isLoading,
    String? message,
  }) {
    return NotificationInboxState(
      notifications: notifications ?? this.notifications,
      isLoading: isLoading ?? this.isLoading,
      message: message ?? this.message,
    );
  }
}
