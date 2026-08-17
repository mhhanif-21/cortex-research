// Purpose: provide the deterministic local inbox seam used by the S6 MVP.
// The production encrypted database/push adapter is intentionally out of scope.

import 'notification_models.dart';

abstract class NotificationRepository {
  Future<List<NotificationEvent>> load();

  Future<bool> persistBeforePush(
    NotificationEvent event, {
    required bool pushSucceeds,
  });

  Future<void> markRead(String notificationId);
}
class FakeNotificationRepository implements NotificationRepository {
  FakeNotificationRepository({List<NotificationEvent>? initial})
      : _notifications = List<NotificationEvent>.from(
          initial ?? const <NotificationEvent>[],
        );

  final List<NotificationEvent> _notifications;

  @override
  Future<List<NotificationEvent>> load() async {
    return List<NotificationEvent>.unmodifiable(_notifications);
  }

  @override
  Future<bool> persistBeforePush(
    NotificationEvent event, {
    required bool pushSucceeds,
  }) async {
    if (_notifications.any(
      (candidate) => candidate.notificationId == event.notificationId,
    )) {
      return false;
    }
    // The event is stored before delivery so push failure is only a delivery
    // degradation and never removes the in-app fallback.
    _notifications.insert(
      0,
      event.copyWith(pushFailed: !pushSucceeds),
    );
    return true;
  }

  @override
  Future<void> markRead(String notificationId) async {
    final index = _notifications.indexWhere(
      (candidate) => candidate.notificationId == notificationId,
    );
    if (index < 0) return;
    _notifications[index] = _notifications[index].copyWith(isRead: true);
  }
}
