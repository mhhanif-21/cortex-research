// Purpose: membuka jumlah belum dibaca inbox terautentikasi untuk lencana lonceng shell.
// Jumlah selalu berasal dari hasil inbox Core nyata; pemuatan gagal mempertahankan jumlah sebelumnya alih-alih merekayasa state baru.

import 'package:flutter/widgets.dart';

import '../core_workflows/core_workflow_repository.dart';
import 'notification_models.dart';

typedef NotificationInboxLoader =
    Future<CoreWorkflowResult<List<NotificationEvent>>> Function();

/// Pengendali jumlah notifikasi belum dibaca yang dipakai lencana shell.
class NotificationBadgeController extends ChangeNotifier {
  NotificationBadgeController({required NotificationInboxLoader loadInbox})
    : _loadInbox = loadInbox;

  final NotificationInboxLoader _loadInbox;
  int _unreadCount = 0;

  int get unreadCount => _unreadCount;

  bool get hasUnread => _unreadCount > 0;

  /// Memuat ulang jumlah notifikasi belum dibaca dari inbox Core.
  Future<void> refresh() async {
    final result = await _loadInbox();
    if (result.state == CoreWorkflowState.empty) {
      // Inbox kosong adalah hasil baca yang sah, sehingga jumlah lama tidak boleh bertahan.
      _updateCount(0);
      return;
    }
    if (!result.isReady || result.value == null) return;
    _updateCount(result.value!.where((event) => !event.isRead).length);
  }

  /// Menyimpan jumlah baru dan memberi tahu pendengar hanya saat nilainya berubah.
  void _updateCount(int count) {
    if (count == _unreadCount) return;
    _unreadCount = count;
    notifyListeners();
  }
}

/// InheritedNotifier yang membagikan pengendali lencana ke sub-pohon shell.
class NotificationBadgeScope
    extends InheritedNotifier<NotificationBadgeController> {
  const NotificationBadgeScope({
    super.key,
    NotificationBadgeController? controller,
    required super.child,
  }) : super(notifier: controller);

  /// Mengambil pengendali lencana terdekat; null bila shell tanpa controller.
  static NotificationBadgeController? maybeOf(BuildContext context) {
    return context
        .dependOnInheritedWidgetOfExactType<NotificationBadgeScope>()
        ?.notifier;
  }
}
