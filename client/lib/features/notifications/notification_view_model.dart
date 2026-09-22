// Purpose: expose inbox state and read/unread mutations to the notification UI.

import 'package:flutter/foundation.dart';

import 'notification_handler.dart';
import 'notification_models.dart';
import 'notification_repository.dart';

class NotificationViewModel extends ChangeNotifier {
  NotificationViewModel({
    required NotificationRepository repository,
    NotificationHandler? handler,
  })  : _repository = repository,
        _handler = handler ?? NotificationHandler(repository: repository);

  final NotificationRepository _repository;
  final NotificationHandler _handler;
  NotificationInboxState _state = const NotificationInboxState();

  NotificationInboxState get state => _state;
  NotificationHandler get handler => _handler;

  Future<void> load() async {
    _state = _state.copyWith(isLoading: true, message: 'Memuat notifikasi...');
    notifyListeners();
    final notifications = await _repository.load();
    _state = NotificationInboxState(
      notifications: notifications,
      message: notifications.isEmpty ? 'Belum ada notifikasi.' : '',
    );
    notifyListeners();
  }

  Future<NotificationPayloadResult> receive(
    Map<String, Object?> payload, {
    required bool pushSucceeds,
  }) async {
    final result = await _handler.handle(
      payload,
      pushSucceeds: pushSucceeds,
    );
    if (result.isValid) await load();
    return result;
  }

  Future<void> markRead(String notificationId) async {
    final cleanId = notificationId.trim();
    if (cleanId.isEmpty) return;

    final index = _state.notifications.indexWhere(
      (item) => item.notificationId == cleanId,
    );
    if (index >= 0 && !_state.notifications[index].isRead) {
      final updatedList = List<NotificationEvent>.from(_state.notifications);
      updatedList[index] = _state.notifications[index].copyWith(
        isRead: true,
        readAt: DateTime.now().toUtc(),
      );
      _state = _state.copyWith(notifications: updatedList);
      notifyListeners();
    }

    try {
      await _repository.markRead(cleanId);
      final notifications = await _repository.load();
      _state = _state.copyWith(notifications: notifications);
      notifyListeners();
    } catch (_) {
      // Keep optimistic read state on transient failures
    }
  }
}
