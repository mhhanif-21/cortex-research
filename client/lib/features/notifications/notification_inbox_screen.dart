// Tujuan: menampilkan inbox berhalaman dengan unread global dan pemulihan error.

import 'package:flutter/material.dart';

import '../../core/navigation/app_routes.dart';
import '../../core/utils/date_time.dart';
import 'notification_deeplink.dart';
import 'notification_models.dart';
import 'notification_repository.dart';

/// Layar inbox yang memisahkan status kosong, gagal, dan halaman lanjutan.
class NotificationInboxScreen extends StatefulWidget {
  const NotificationInboxScreen({
    super.key,
    required this.repository,
    required this.session,
    this.onDailyListRequested,
  });

  final NotificationRepository repository;
  final SessionState session;
  final ValueChanged<NotificationEvent>? onDailyListRequested;

  @override
  State<NotificationInboxScreen> createState() =>
      _NotificationInboxScreenState();
}

class _NotificationInboxScreenState extends State<NotificationInboxScreen> {
  final List<NotificationEvent> _items = <NotificationEvent>[];
  String? _nextCursor;
  String? _error;
  int _unreadCount = 0;
  bool _loading = true;
  bool _loadingMore = false;
  bool _markingAll = false;

  @override
  void initState() {
    super.initState();
    _loadFirstPage();
  }

  /// Mengganti seluruh halaman inbox dan mempertahankan kegagalan secara eksplisit.
  Future<void> _loadFirstPage() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final page = await widget.repository.loadPage();
      if (!mounted) return;
      setState(() {
        _items
          ..clear()
          ..addAll(page.items);
        _nextCursor = page.nextCursor;
        _unreadCount = page.unreadCount;
        _loading = false;
      });
    } on NotificationRepositoryException catch (error) {
      if (!mounted) return;
      setState(() {
        _error = error.message;
        _loading = false;
      });
    }
  }

  /// Menambahkan halaman berikutnya tanpa mengubah item yang telah dimuat.
  Future<void> _loadMore() async {
    final cursor = _nextCursor;
    if (cursor == null || _loadingMore) return;
    setState(() => _loadingMore = true);
    try {
      final page = await widget.repository.loadPage(cursor: cursor);
      if (!mounted) return;
      setState(() {
        _items.addAll(page.items);
        _nextCursor = page.nextCursor;
        _unreadCount = page.unreadCount;
        _loadingMore = false;
      });
    } on NotificationRepositoryException catch (error) {
      if (!mounted) return;
      setState(() {
        _error = error.message;
        _loadingMore = false;
      });
    }
  }

  /// Memperbarui unread global setelah operasi baca massal berhasil.
  Future<void> _markAllRead() async {
    if (_markingAll || _unreadCount == 0) return;
    setState(() => _markingAll = true);
    try {
      final unreadCount = await widget.repository.markAllRead();
      if (!mounted) return;
      setState(() {
        _unreadCount = unreadCount;
        for (var index = 0; index < _items.length; index++) {
          _items[index] = _items[index].copyWith(isRead: true);
        }
      });
      try {
        final refreshedPage = await widget.repository.loadPage();
        if (!mounted) return;
        setState(() {
          _items
            ..clear()
            ..addAll(refreshedPage.items);
          _nextCursor = refreshedPage.nextCursor;
          _unreadCount = refreshedPage.unreadCount;
        });
      } on NotificationRepositoryException catch (error) {
        if (mounted) _showMessage(error.message);
      }
      if (mounted) {
        setState(() => _markingAll = false);
      }
    } on NotificationRepositoryException catch (error) {
      if (!mounted) return;
      setState(() => _markingAll = false);
      _showMessage(error.message);
    }
  }

  /// Menandai event yang belum dibaca lalu meneruskan target yang diotorisasi.
  Future<void> _open(NotificationEvent event) async {
    if (!event.isRead) {
      try {
        await widget.repository.markRead(event.notificationId);
        if (!mounted) return;
        setState(() {
          final index = _items.indexWhere(
            (item) => item.notificationId == event.notificationId,
          );
          if (index >= 0) _items[index] = _items[index].copyWith(isRead: true);
          if (_unreadCount > 0) _unreadCount -= 1;
        });
      } on NotificationRepositoryException catch (error) {
        if (!mounted) return;
        _showMessage(error.message);
      }
    }
    if (!mounted) return;
    if (event.isDailyListEvent && widget.onDailyListRequested != null) {
      widget.onDailyListRequested!(event);
      return;
    }
    final decision = NotificationDeepLinkAuthorizer().authorizeEvent(
      event,
      widget.session,
    );
    if (!decision.isAllowed || decision.routeName == null) {
      Navigator.of(context).pushNamed('/not-found');
      return;
    }
    Navigator.of(
      context,
    ).pushNamed(decision.routeName!, arguments: decision.resourceId);
  }

  /// Menampilkan kegagalan operasi singkat tanpa mengganti konten inbox.
  void _showMessage(String message) {
    ScaffoldMessenger.of(
      context,
    ).showSnackBar(SnackBar(content: Text(message)));
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Notifications'),
        actions: <Widget>[
          if (_unreadCount > 0)
            TextButton(
              key: const ValueKey('notification-mark-all-read'),
              onPressed: _markingAll ? null : _markAllRead,
              child: Text(_markingAll ? 'Marking…' : 'Mark all read'),
            ),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: _loadFirstPage,
        child: _buildBody(context),
      ),
    );
  }

  /// Merender status awal, error yang dapat dicoba ulang, atau daftar inbox.
  Widget _buildBody(BuildContext context) {
    if (_loading && _items.isEmpty) {
      return const Center(child: CircularProgressIndicator());
    }
    if (_error != null && _items.isEmpty) {
      return ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        children: <Widget>[
          const SizedBox(height: 140),
          const Text('Notifications unavailable', textAlign: TextAlign.center),
          Padding(
            padding: const EdgeInsets.all(16),
            child: Text(_error!, textAlign: TextAlign.center),
          ),
          Center(
            child: TextButton(
              onPressed: _loadFirstPage,
              child: const Text('Try again'),
            ),
          ),
        ],
      );
    }
    if (_items.isEmpty) {
      return ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        children: const <Widget>[
          SizedBox(height: 140),
          Text('You’re all caught up', textAlign: TextAlign.center),
          SizedBox(height: 8),
          Text(
            'New notifications will appear here.',
            textAlign: TextAlign.center,
          ),
        ],
      );
    }
    return ListView(
      physics: const AlwaysScrollableScrollPhysics(),
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 24),
      children: <Widget>[
        Text(
          _unreadCount == 0
              ? 'All notifications read'
              : '$_unreadCount unread notifications',
          key: const ValueKey('notification-inbox-summary'),
        ),
        const SizedBox(height: 12),
        ..._items.map((event) => _notificationCard(event)),
        if (_error != null)
          Text(_error!, key: const ValueKey('notification-page-error')),
        if (_nextCursor != null)
          Center(
            child: TextButton(
              key: const ValueKey('notification-load-more'),
              onPressed: _loadingMore ? null : _loadMore,
              child: Text(_loadingMore ? 'Loading…' : 'Load more'),
            ),
          ),
      ],
    );
  }

  /// Menampilkan event sebagai baris yang jelas status dan waktu terjadinya.
  Widget _notificationCard(NotificationEvent event) {
    final readOnlyDailyList =
        event.isDailyListEvent && event.isExpiredDailyList;
    return Card(
      key: ValueKey('notification-${event.notificationId}'),
      child: ListTile(
        key: ValueKey('notification-open-${event.notificationId}'),
        onTap: () => _open(event),
        title: Text(event.title),
        subtitle: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text(event.body),
            for (final title in event.paperTitles)
              Padding(
                padding: const EdgeInsets.only(top: 4),
                child: Text(
                  title,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                ),
              ),
            const SizedBox(height: 4),
            Text(formatAuditTimestamp(event.createdAt)),
            if (readOnlyDailyList) const Text('Daily list is read-only'),
          ],
        ),
        trailing: Text(event.isRead ? 'Read' : 'Unread'),
      ),
    );
  }
}
