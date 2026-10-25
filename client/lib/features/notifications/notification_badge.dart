// Purpose: membuka jumlah belum dibaca inbox terautentikasi untuk lencana lonceng shell.
// Jumlah selalu berasal dari hasil inbox Core nyata; pemuatan gagal mempertahankan jumlah sebelumnya alih-alih merekayasa state baru.

import 'package:flutter/widgets.dart';

import 'notification_repository.dart';

/// Pengendali jumlah notifikasi belum dibaca yang dipakai lencana shell.
class NotificationBadgeController extends ChangeNotifier {
  NotificationBadgeController({required NotificationRepository repository})
    : _repository = repository;

  final NotificationRepository _repository;
  int _unreadCount = 0;
  bool _disposed = false;

  /// Mengabaikan hasil pemuatan lencana dari scope akun yang sudah dibuang.
  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }

  int get unreadCount => _unreadCount;

  bool get hasUnread => _unreadCount > 0;

  /// Memuat ulang jumlah notifikasi belum dibaca dari inbox Core.
  Future<void> refresh() async {
    try {
      final page = await _repository.loadPage();
      _updateCount(page.unreadCount);
    } on NotificationRepositoryException {
      // Kegagalan mempertahankan nilai terakhir agar badge tidak berkedip ke nol.
    }
  }

  /// Menyimpan jumlah baru dan memberi tahu pendengar hanya saat nilainya berubah.
  void _updateCount(int count) {
    if (_disposed || count == _unreadCount) return;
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
