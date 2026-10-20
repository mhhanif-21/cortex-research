// Menampilkan daftar paper yang di-skip AI sesuai board SkippedList.
// Data berasal dari SkippedPapersPort dan tidak pernah dikarang saat kosong.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_state_views.dart';
import 'audit_widgets.dart';
import 'skipped_papers_port.dart';

/// Menampilkan daftar skipped yang dikelompokkan per tanggal daftar harian.
class AuditSkippedList extends StatelessWidget {
  /// Membuat daftar skipped dengan snapshot, state muat, dan aksi buka detail.
  const AuditSkippedList({
    super.key,
    required this.snapshot,
    required this.isLoading,
    required this.onRetry,
    required this.onOpenPaper,
  });

  final SkippedPapersSnapshot? snapshot;
  final bool isLoading;
  final VoidCallback onRetry;
  final ValueChanged<SkippedPaper> onOpenPaper;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    if (isLoading && snapshot == null) {
      return const Padding(
        padding: EdgeInsets.symmetric(vertical: 48),
        child: Center(child: CircularProgressIndicator()),
      );
    }
    final current = snapshot;
    if (current == null || !current.isReady) {
      return Column(
        key: const ValueKey('audit-skipped-unavailable'),
        children: <Widget>[
          AppEmptyState(
            icon: Icons.auto_awesome_outlined,
            title: 'Skipped by AI',
            message: current == null || current.message.isEmpty
                ? 'Skipped paper history is not available yet.'
                : current.message,
            actionLabel: 'Try again',
            onAction: onRetry,
          ),
        ],
      );
    }
    if (current.groups.isEmpty) {
      return const AppEmptyState(
        key: ValueKey('audit-skipped-empty'),
        icon: Icons.inbox_outlined,
        title: 'Nothing skipped yet',
        message: 'When a daily list closes, papers AI skips will appear here.',
      );
    }
    return Column(
      key: const ValueKey('audit-skipped-list'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 16, 20, 4),
          child: Text(
            'Skipped by AI',
            style: TextStyle(
              fontSize: 22,
              fontWeight: FontWeight.w700,
              color: tokens.ink,
            ),
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 0, 20, 8),
          child: Text(
            '${current.totalCount} paper'
            '${current.totalCount == 1 ? '' : 's'} · all time',
            style: TextStyle(fontSize: 12.5, color: tokens.inkSoft),
          ),
        ),
        for (final group in current.groups) ...<Widget>[
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 12, 20, 6),
            child: Row(
              children: <Widget>[
                Expanded(
                  child: Text(
                    auditGroupDateLabel(group.localDate),
                    style: TextStyle(
                      fontSize: 13,
                      fontWeight: FontWeight.w700,
                      color: tokens.ink2,
                    ),
                  ),
                ),
                Text(
                  '${group.papers.length} skipped',
                  style: TextStyle(fontSize: 12, color: tokens.inkSoft),
                ),
              ],
            ),
          ),
          for (final paper in group.papers)
            AuditPaperCard(
              key: ValueKey('audit-skipped-${paper.paperId}'),
              title: paper.title,
              authors: paper.authors,
              category: paper.category,
              arxivId: paper.arxivId,
              statusLabel: 'Skipped by AI',
              reason: paper.reason,
              reasonKey: ValueKey('audit-reason-${paper.paperId}'),
              onTap: () => onOpenPaper(paper),
            ),
        ],
        const SizedBox(height: 24),
      ],
    );
  }
}
