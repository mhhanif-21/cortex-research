// Purpose: menyediakan seam inbox lokal deterministik yang dipakai MVP S6.
// Adaptor basis data terenkripsi dan push produksi sengaja berada di luar lingkup.

import 'notification_models.dart';

abstract class NotificationRepository {
  Future<List<NotificationEvent>> load();

  /// Memuat satu halaman inbox dan total unread seluruh halaman dari server.
  Future<NotificationPage> loadPage({String? cursor, int pageSize = 25});

  Future<bool> persistBeforePush(
    NotificationEvent event, {
    required bool pushSucceeds,
  });

  Future<void> markRead(String notificationId);

  /// Menandai seluruh notifikasi yang belum dibaca pada scope sesi aktif.
  Future<int> markAllRead();
}

/// Halaman inbox dengan cursor dan unread global yang dikirim server.
class NotificationPage {
  const NotificationPage({
    required this.items,
    required this.nextCursor,
    required this.unreadCount,
  });

  final List<NotificationEvent> items;
  final String? nextCursor;
  final int unreadCount;
}

/// Kesalahan pemuatan inbox agar UI tidak menyamarkannya sebagai inbox kosong.
class NotificationRepositoryException implements Exception {
  const NotificationRepositoryException(this.message);

  final String message;

  @override
  String toString() => message;
}
