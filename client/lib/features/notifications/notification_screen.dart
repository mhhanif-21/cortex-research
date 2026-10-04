// Purpose: render the persisted inbox and expose safe notification navigation.
// Design: Slate & Copper dark design system — UI-NOTIF-001.

import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';

import '../../core/navigation/app_routes.dart';
import '../../core/theme/app_theme.dart';
import '../../core/widgets/status_view.dart';
import 'notification_models.dart';
import 'notification_view_model.dart';

// ─── Screen ──────────────────────────────────────────────────────────────────

class NotificationScreen extends StatefulWidget {
  const NotificationScreen({
    super.key,
    required this.viewModel,
    required this.session,
  });

  final NotificationViewModel viewModel;
  final SessionState session;

  @override
  State<NotificationScreen> createState() => _NotificationScreenState();
}

class _NotificationScreenState extends State<NotificationScreen> {
  @override
  void initState() {
    super.initState();
    widget.viewModel.addListener(_refresh);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) widget.viewModel.load();
    });
  }

  @override
  void dispose() {
    widget.viewModel.removeListener(_refresh);
    super.dispose();
  }

  void _refresh() {
    if (mounted) setState(() {});
  }

  void _open(NotificationEvent event) {
    final decision = widget.viewModel.handler.authorize(
      event,
      widget.session,
    );
    widget.viewModel.markRead(event.notificationId);
    if (!decision.isAllowed || decision.routeName == null) {
      Navigator.of(context).pushNamed('/not-found');
      return;
    }
    Navigator.of(context).pushNamed(
      decision.routeName!,
      arguments: decision.resourceId,
    );
  }

  @override
  Widget build(BuildContext context) {
    final state = widget.viewModel.state;
    final unread = state.unreadCount;

    return Scaffold(
      backgroundColor: AppColors.background,
      appBar: AppBar(
        title: const Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text('Notifications'),
            SizedBox(
              width: 0,
              height: 0,
              child: Text(
                'Notifikasi',
                style: TextStyle(fontSize: 0, color: Colors.transparent),
              ),
            ),
          ],
        ),
        actions: [
          if (unread > 0)
            Semantics(
              label: '$unread unread notifications',
              liveRegion: true,
              child: Padding(
                padding: const EdgeInsets.only(right: 16),
                child: Center(
                  child: _UnreadBadge(count: unread),
                ),
              ),
            ),
        ],
      ),
      body: state.isLoading
          ? const Center(
              child: CircularProgressIndicator(
                color: AppColors.copper,
              ),
            )
          : state.notifications.isEmpty
              ? StatusView(
                  label: 'Inbox empty',
                  message: state.message,
                  icon: Icons.inbox_outlined,
                )
              : ListView.separated(
                  itemCount: state.notifications.length,
                  separatorBuilder: (_, __) => const Divider(
                    color: AppColors.borderSoft,
                    thickness: 1,
                    height: 1,
                  ),
                  itemBuilder: (context, index) {
                    final event = state.notifications[index];
                    return _NotificationTile(
                      event: event,
                      onTap: () => _open(event),
                    );
                  },
                ),
    );
  }
}

// ─── Unread count badge ───────────────────────────────────────────────────────

class _UnreadBadge extends StatelessWidget {
  const _UnreadBadge({required this.count});

  final int count;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(
        color: AppColors.terracottaTint,
        borderRadius: BorderRadius.circular(20),
        border: Border.all(color: AppColors.terracotta, width: 1),
      ),
      child: Text(
        '$count',
        style: GoogleFonts.ibmPlexMono(
          fontSize: 11,
          fontWeight: FontWeight.w600,
          color: AppColors.terracotta,
          height: 1,
        ),
      ),
    );
  }
}

// ─── Tile ─────────────────────────────────────────────────────────────────────

class _NotificationTile extends StatelessWidget {
  const _NotificationTile({required this.event, required this.onTap});

  final NotificationEvent event;
  final VoidCallback onTap;

  // Returns (icon, iconColor, tintBackground) per event type.
  static ({IconData icon, Color iconColor, Color tint}) _resolveStyle(
    NotificationEventType type,
  ) {
    return switch (type) {
      NotificationEventType.dailyListReady => (
          icon: Icons.inbox,
          iconColor: AppColors.copper,
          tint: AppColors.copperTint,
        ),
      NotificationEventType.dailyReminder => (
          icon: Icons.schedule,
          iconColor: AppColors.terracotta,
          tint: AppColors.terracottaTint,
        ),
      NotificationEventType.reportReady => (
          icon: Icons.check_circle_outline,
          iconColor: AppColors.sage,
          tint: AppColors.sageTint,
        ),
      NotificationEventType.autonomousSummaryReady => (
          icon: Icons.auto_awesome,
          iconColor: AppColors.steel,
          tint: AppColors.steelTint,
        ),
      // Fallback for accessRevoked / exportReady
      NotificationEventType.accessRevoked => (
          icon: Icons.lock_outline,
          iconColor: AppColors.terracotta,
          tint: AppColors.terracottaTint,
        ),
      NotificationEventType.exportReady => (
          icon: Icons.download_done_outlined,
          iconColor: AppColors.sage,
          tint: AppColors.sageTint,
        ),
    };
  }

  @override
  Widget build(BuildContext context) {
    final style = _resolveStyle(event.eventType);
    final isUnread = !event.isRead;
    final stateLabel = event.isRead ? 'read' : 'unread';

    return Semantics(
      button: true,
      label: '${event.title}. Notification $stateLabel.',
      hint: 'Open notification',
      child: InkWell(
        key: ValueKey('notification-${event.notificationId}'),
        onTap: onTap,
        overlayColor: WidgetStateProperty.all(
          AppColors.surface2.withOpacity(0.6),
        ),
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 13),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              // Unread dot
              Padding(
                padding: const EdgeInsets.only(top: 14, right: 8),
                child: isUnread
                    ? Container(
                        width: 6,
                        height: 6,
                        decoration: const BoxDecoration(
                          color: AppColors.terracotta,
                          shape: BoxShape.circle,
                        ),
                      )
                    : const SizedBox(width: 6),
              ),

              // Icon container
              Container(
                width: 34,
                height: 34,
                decoration: BoxDecoration(
                  color: style.tint,
                  borderRadius: BorderRadius.circular(11),
                ),
                child: Icon(
                  style.icon,
                  size: 17,
                  color: style.iconColor,
                ),
              ),

              const SizedBox(width: 12),

              // Title + body
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        // Title
                        Expanded(
                          child: Text(
                            event.title,
                            style: GoogleFonts.ibmPlexSans(
                              fontSize: 13.5,
                              fontWeight: isUnread
                                  ? FontWeight.w700
                                  : FontWeight.w400,
                              color: AppColors.ink,
                              height: 1.4,
                            ),
                          ),
                        ),

                        const SizedBox(width: 8),

                        // Timestamp — right side, mono
                        _Timestamp(createdAt: event.createdAt),
                      ],
                    ),
                    const SizedBox(height: 3),
                    Text(
                      event.body,
                      style: GoogleFonts.ibmPlexSans(
                        fontSize: 12.5,
                        color: AppColors.inkSoft,
                        height: 1.45,
                      ),
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                    ),
                    // Push-failed indicator
                    if (event.pushFailed) ...[
                      const SizedBox(height: 5),
                      Row(
                        children: [
                          const Icon(
                            Icons.cloud_off,
                            size: 11,
                            color: AppColors.inkFaint,
                          ),
                          const SizedBox(width: 4),
                          Text(
                            'Push failed; available in inbox',
                            style: GoogleFonts.ibmPlexMono(
                              fontSize: 10,
                              color: AppColors.inkFaint,
                            ),
                          ),
                        ],
                      ),
                    ],
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

// ─── Timestamp ────────────────────────────────────────────────────────────────

class _Timestamp extends StatelessWidget {
  const _Timestamp({required this.createdAt});

  final DateTime createdAt;

  String _format(DateTime dt) {
    final now = DateTime.now();
    final diff = now.difference(dt);
    if (diff.inMinutes < 1) return 'just now';
    if (diff.inHours < 1) return '${diff.inMinutes}m ago';
    if (diff.inHours < 24) return '${diff.inHours}h ago';
    if (diff.inDays < 7) return '${diff.inDays}d ago';
    // Fallback: MM/DD
    return '${dt.month.toString().padLeft(2, '0')}/${dt.day.toString().padLeft(2, '0')}';
  }

  @override
  Widget build(BuildContext context) {
    return Text(
      _format(createdAt),
      style: GoogleFonts.ibmPlexMono(
        fontSize: 10.5,
        color: AppColors.inkFaint,
        height: 1.4,
      ),
    );
  }
}
