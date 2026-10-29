// Menyediakan kartu inbox notifikasi per jenis dengan status dan aksi nyata.
// Seluruh warna diambil dari token tema agar enam kombinasi tema tetap konsisten.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/utils/date_time.dart';
import 'notification_models.dart';

/// Menampilkan satu notifikasi lengkap dengan indikator belum dibaca dan aksi.
class NotificationInboxCard extends StatelessWidget {
  /// Membuat kartu dari event nyata dengan aksi buka yang diberikan pemanggil.
  const NotificationInboxCard({
    super.key,
    required this.event,
    required this.onOpen,
  });

  final NotificationEvent event;
  final VoidCallback onOpen;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final (tint, foreground) = _palette(tokens);
    return Container(
      margin: const EdgeInsets.only(top: 8),
      decoration: BoxDecoration(
        color: tokens.surface,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: tokens.border),
      ),
      clipBehavior: Clip.antiAlias,
      child: Material(
        color: tokens.transparent,
        child: InkWell(
          key: ValueKey('notification-open-${event.notificationId}'),
          onTap: onOpen,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(12, 12, 16, 12),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                SizedBox(
                  width: 8,
                  child: event.isRead
                      ? null
                      : Container(
                          key: ValueKey(
                            'notification-unread-${event.notificationId}',
                          ),
                          width: 8,
                          height: 8,
                          decoration: BoxDecoration(
                            color: tokens.copper,
                            shape: BoxShape.circle,
                          ),
                        ),
                ),
                const SizedBox(width: 8),
                _IconBadge(
                  icon: _iconFor(event.eventType),
                  tint: tint,
                  foreground: foreground,
                ),
                const SizedBox(width: 12),
                Expanded(child: _buildContent(context, tokens)),
              ],
            ),
          ),
        ),
      ),
    );
  }

  /// Menyusun judul, isi, judul paper, dan baris status kartu.
  Widget _buildContent(BuildContext context, AppThemeTokens tokens) {
    final statusChip = _statusChip(context);
    final actionLabel = _actionLabel(event.eventType);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Expanded(
              child: Text(
                event.title,
                style: TextStyle(
                  fontSize: 14,
                  fontWeight: FontWeight.w700,
                  height: 1.3,
                  color: tokens.ink,
                ),
              ),
            ),
            const SizedBox(width: 8),
            Text(
              formatTimeHm(event.createdAt),
              style: TextStyle(fontSize: 12, color: tokens.inkSoft),
            ),
          ],
        ),
        const SizedBox(height: 3),
        Text(
          event.body,
          style: TextStyle(fontSize: 13, height: 1.4, color: tokens.ink2),
        ),
        if (event.paperTitles.isNotEmpty)
          const Text(
            'Selected for reports',
            style: TextStyle(fontWeight: FontWeight.w600),
          ),
        for (final title in event.paperTitles)
          Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Text(
              title,
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(fontSize: 13, height: 1.4, color: tokens.ink2),
            ),
          ),
        if (event.skippedPaperTitles.isNotEmpty) ...[
          const SizedBox(height: 8),
          const Text('Skipped', style: TextStyle(fontWeight: FontWeight.w600)),
          for (final title in event.skippedPaperTitles) Text(title),
        ],
        if (statusChip != null ||
            actionLabel != null ||
            !event.isRead) ...<Widget>[
          const SizedBox(height: 8),
          Wrap(
            spacing: 8,
            runSpacing: 6,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: <Widget>[
              if (statusChip != null) statusChip,
              if (actionLabel != null)
                Text(
                  actionLabel,
                  style: TextStyle(
                    fontSize: 13,
                    fontWeight: FontWeight.w600,
                    color: tokens.steelText,
                  ),
                ),
              if (!event.isRead)
                Text(
                  'New',
                  style: TextStyle(
                    fontSize: 12,
                    fontWeight: FontWeight.w700,
                    color: tokens.copper,
                  ),
                ),
            ],
          ),
        ],
      ],
    );
  }

  /// Menyusun chip status daftar harian dari metadata umur server.
  Widget? _statusChip(BuildContext context) {
    if (!event.isDailyListEvent) return null;
    final tokens = context.appThemeTokens;
    if (event.isExpiredDailyList) {
      return _InboxChip(
        label: event.eventType == NotificationEventType.inactivityPapersSelected
            ? 'Selection complete'
            : 'Selection closed',
        background: tokens.surface2,
        foreground: tokens.ink2,
      );
    }
    final ageHours = event.ageHours;
    return _InboxChip(
      label: event.dailyListCanSelect != null || ageHours == null
          ? 'Open'
          : 'Open · ${NotificationEvent.retentionHours - ageHours} h left',
      background: tokens.copperTint,
      foreground: tokens.copper,
    );
  }

  /// Mengembalikan warna latar dan ikon kartu sesuai jenis event.
  (Color, Color) _palette(AppThemeTokens tokens) {
    return switch (event.eventType) {
      NotificationEventType.reportReady ||
      NotificationEventType.reportComplete => (
        tokens.sageTint,
        tokens.sageText,
      ),
      NotificationEventType.reportFailed => (
        tokens.terracottaTint,
        tokens.terracottaText,
      ),
      NotificationEventType.inactivityPapersSelected ||
      NotificationEventType.autonomousSummaryReady => (
        tokens.steelTint,
        tokens.steelText,
      ),
      NotificationEventType.accessRevoked => (
        tokens.terracottaTint,
        tokens.terracottaText,
      ),
      NotificationEventType.dailyListReady ||
      NotificationEventType.dailyReminder => (tokens.copperTint, tokens.copper),
    };
  }

  /// Mengembalikan ikon kartu sesuai jenis event.
  IconData _iconFor(NotificationEventType type) {
    return switch (type) {
      NotificationEventType.dailyListReady ||
      NotificationEventType.dailyReminder => Icons.event_available_outlined,
      NotificationEventType.reportReady ||
      NotificationEventType.reportComplete => Icons.check_circle_outline,
      NotificationEventType.reportFailed => Icons.error_outline,
      NotificationEventType.inactivityPapersSelected =>
        Icons.auto_awesome_outlined,
      NotificationEventType.autonomousSummaryReady => Icons.insights_outlined,
      NotificationEventType.accessRevoked => Icons.lock_outline,
    };
  }

  /// Mengembalikan label aksi nyata kartu atau null bila tanpa aksi khusus.
  String? _actionLabel(NotificationEventType type) {
    return switch (type) {
      NotificationEventType.reportReady ||
      NotificationEventType.reportComplete => 'Open report',
      NotificationEventType.reportFailed => 'Retry in Activity',
      _ => null,
    };
  }
}

/// Menampilkan ikon bulat berwarna token sesuai jenis notifikasi.
class _IconBadge extends StatelessWidget {
  /// Membuat ikon bulat dengan latar tint dan warna ikon yang diberikan.
  const _IconBadge({
    required this.icon,
    required this.tint,
    required this.foreground,
  });

  final IconData icon;
  final Color tint;
  final Color foreground;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: 40,
      height: 40,
      alignment: Alignment.center,
      decoration: BoxDecoration(color: tint, shape: BoxShape.circle),
      child: Icon(icon, size: 20, color: foreground),
    );
  }
}

/// Menampilkan chip status ringkas dengan warna token yang diberikan.
class _InboxChip extends StatelessWidget {
  /// Membuat chip dengan label dan warna latar serta teks token.
  const _InboxChip({
    required this.label,
    required this.background,
    required this.foreground,
  });

  final String label;
  final Color background;
  final Color foreground;

  @override
  Widget build(BuildContext context) {
    return Container(
      height: 24,
      padding: const EdgeInsets.symmetric(horizontal: 8),
      alignment: Alignment.center,
      decoration: BoxDecoration(
        color: background,
        borderRadius: BorderRadius.circular(12),
      ),
      child: Text(
        label,
        style: TextStyle(
          fontSize: 12,
          fontWeight: FontWeight.w600,
          color: foreground,
        ),
      ),
    );
  }
}
