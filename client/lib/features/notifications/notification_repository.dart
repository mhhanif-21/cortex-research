// Purpose: menyediakan seam inbox lokal deterministik yang dipakai MVP S6.
// Adaptor basis data terenkripsi dan push produksi sengaja berada di luar lingkup.

import 'notification_models.dart';

abstract class NotificationRepository {
  Future<List<NotificationEvent>> load();

  Future<bool> persistBeforePush(
    NotificationEvent event, {
    required bool pushSucceeds,
  });

  Future<void> markRead(String notificationId);
}
