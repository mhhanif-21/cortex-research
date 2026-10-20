// Menampilkan inbox notifikasi berhalaman dengan filter, aksi baca, dan deep link.
// Seluruh state kosong, error, dan kartu dibedakan secara jujur dari data server.

import 'package:flutter/material.dart';

import '../../core/navigation/app_routes.dart';
import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';
import '../../core/ui/app_state_views.dart';
import '../../core/utils/date_time.dart';
import 'notification_badge.dart';
import 'notification_deeplink.dart';
import 'notification_inbox_cards.dart';
import 'notification_models.dart';
import 'notification_repository.dart';

/// Menetapkan filter tampilan inbox notifikasi.
enum NotificationInboxFilter { all, unread }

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
  NotificationInboxFilter _filter = NotificationInboxFilter.all;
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

  /// Daftar item yang lolos filter aktif tanpa mengubah data server.
  List<NotificationEvent> get _visibleItems =>
      _filter == NotificationInboxFilter.unread
      ? _items.where((item) => !item.isRead).toList(growable: false)
      : _items;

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

  /// Menambahkan halaman berikutnya tanpa menduplikasi item yang telah dimuat.
  Future<void> _loadMore() async {
    final cursor = _nextCursor;
    if (cursor == null || _loadingMore) return;
    setState(() => _loadingMore = true);
    try {
      final page = await widget.repository.loadPage(cursor: cursor);
      if (!mounted) return;
      setState(() {
        final seen = _items.map((item) => item.notificationId).toSet();
        for (final item in page.items) {
          if (seen.add(item.notificationId)) _items.add(item);
        }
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
        _markingAll = false;
      });
      _syncBadge();
      await _reloadAfterBulk();
    } on NotificationRepositoryException catch (error) {
      if (!mounted) return;
      setState(() => _markingAll = false);
      _showMessage(error.message);
    }
  }

  /// Memuat ulang halaman pertama setelah operasi baca massal berhasil.
  Future<void> _reloadAfterBulk() async {
    try {
      final page = await widget.repository.loadPage();
      if (!mounted) return;
      setState(() {
        _items
          ..clear()
          ..addAll(page.items);
        _nextCursor = page.nextCursor;
        _unreadCount = page.unreadCount;
      });
    } on NotificationRepositoryException catch (error) {
      if (mounted) _showMessage(error.message);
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
        _syncBadge();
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

  /// Membuka halaman pengaturan notifikasi dari tautan state kosong.
  void _openSettings() {
    Navigator.of(context).pushNamed(AppRoutes.settings);
  }

  /// Menyegarkan lencana shell setelah operasi baca berhasil.
  void _syncBadge() {
    if (!mounted) return;
    NotificationBadgeScope.maybeOf(context)?.refresh();
  }

  /// Menampilkan kegagalan operasi singkat tanpa mengganti konten inbox.
  void _showMessage(String message) {
    ScaffoldMessenger.of(
      context,
    ).showSnackBar(SnackBar(content: Text(message)));
  }

  /// Mengembalikan true bila event dibuat pada tanggal Jakarta hari ini.
  bool _isToday(NotificationEvent event) {
    final today = jakartaDate(DateTime.now().toUtc());
    return jakartaDate(event.createdAt) == today;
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
              style: TextButton.styleFrom(
                foregroundColor: context.appThemeTokens.steelText,
              ),
              child: Text(_markingAll ? 'Marking…' : 'Mark all read'),
            ),
        ],
      ),
      body: Column(
        children: <Widget>[
          _buildFilter(context),
          Expanded(
            child: RefreshIndicator(
              onRefresh: _loadFirstPage,
              child: _buildBody(context),
            ),
          ),
        ],
      ),
    );
  }

  /// Menampilkan segmented All dan Unread dengan jumlah unread global server.
  Widget _buildFilter(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 4),
      child: AppSegmentedControl<NotificationInboxFilter>(
        segments: <ButtonSegment<NotificationInboxFilter>>[
          const ButtonSegment<NotificationInboxFilter>(
            value: NotificationInboxFilter.all,
            label: Text('All', key: ValueKey('notification-filter-all')),
          ),
          ButtonSegment<NotificationInboxFilter>(
            value: NotificationInboxFilter.unread,
            label: Text(
              'Unread · $_unreadCount',
              key: const ValueKey('notification-filter-unread'),
            ),
          ),
        ],
        selected: <NotificationInboxFilter>{_filter},
        onSelectionChanged: (selection) =>
            setState(() => _filter = selection.single),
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
          const SizedBox(height: 64),
          AppErrorState(
            title: 'Notifications unavailable',
            message: _error!,
            onRetry: _loadFirstPage,
          ),
        ],
      );
    }
    final visible = _visibleItems;
    if (visible.isEmpty) {
      return ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        children: <Widget>[
          const SizedBox(height: 32),
          AppEmptyState(
            icon: Icons.check_circle_outline,
            title: 'You are all caught up',
            message:
                'New daily lists and report updates will show up here. Older ones are under All.',
            actionLabel: 'Notification settings',
            onAction: _openSettings,
          ),
        ],
      );
    }
    return ListView(
      physics: const AlwaysScrollableScrollPhysics(),
      padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
      children: _buildListChildren(context, visible),
    );
  }

  /// Menyusun daftar kartu terkelompok hari ini dan sebelumnya beserta paginasi.
  List<Widget> _buildListChildren(
    BuildContext context,
    List<NotificationEvent> visible,
  ) {
    final today = visible.where(_isToday).toList(growable: false);
    final earlier = visible
        .where((event) => !_isToday(event))
        .toList(growable: false);
    return <Widget>[
      if (today.isNotEmpty) ...<Widget>[
        _buildSectionLabel(context, 'Today'),
        ...today.map((event) => _buildCard(event)),
      ],
      if (earlier.isNotEmpty) ...<Widget>[
        _buildSectionLabel(context, 'Earlier'),
        ...earlier.map((event) => _buildCard(event)),
      ],
      if (_error != null)
        Text(
          _error!,
          key: const ValueKey('notification-page-error'),
          style: TextStyle(color: context.appThemeTokens.terracottaText),
        ),
      if (_nextCursor != null)
        Center(
          child: TextButton(
            key: const ValueKey('notification-load-more'),
            onPressed: _loadingMore ? null : _loadMore,
            child: Text(_loadingMore ? 'Loading…' : 'Load more'),
          ),
        ),
    ];
  }

  /// Menampilkan label bagian daftar dengan warna token yang redup.
  Widget _buildSectionLabel(BuildContext context, String label) {
    return Padding(
      padding: const EdgeInsets.only(top: 16, bottom: 4),
      child: Text(
        label,
        style: TextStyle(
          fontSize: 13,
          fontWeight: FontWeight.w600,
          color: context.appThemeTokens.inkSoft,
        ),
      ),
    );
  }

  /// Membangun kartu notifikasi dengan aksi buka yang diotorisasi.
  Widget _buildCard(NotificationEvent event) {
    return NotificationInboxCard(
      key: ValueKey('notification-${event.notificationId}'),
      event: event,
      onOpen: () => _open(event),
    );
  }
}
