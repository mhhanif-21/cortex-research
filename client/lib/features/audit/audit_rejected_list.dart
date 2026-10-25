// Menampilkan daftar paper yang ditolak pengguna sesuai board RejectedList.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_state_views.dart';
import 'audit_widgets.dart';

/// Menyimpan satu paper yang ditolak pengguna beserta waktu keputusannya.
class RejectedPaper {
  /// Membuat paper rejected dengan metadata nyata dan waktu keputusan.
  const RejectedPaper({
    required this.id,
    required this.title,
    this.authors = const <String>[],
    this.category,
    this.decidedAt,
  });

  final String id;
  final String title;
  final List<String> authors;
  final String? category;
  final DateTime? decidedAt;
}

/// Menampilkan daftar rejected dengan pengelompokan tanggal.
class AuditRejectedList extends StatelessWidget {
  /// Membuat daftar rejected dengan data dan state muat.
  const AuditRejectedList({
    super.key,
    required this.papers,
    required this.isLoading,
    required this.onRetry,
    this.errorMessage,
  });

  final List<RejectedPaper> papers;
  final bool isLoading;
  final VoidCallback onRetry;
  final String? errorMessage;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    if (isLoading && papers.isEmpty) {
      return const Padding(
        padding: EdgeInsets.symmetric(vertical: 48),
        child: Center(child: CircularProgressIndicator()),
      );
    }
    if (errorMessage != null && papers.isEmpty) {
      return AppEmptyState(
        key: const ValueKey('audit-rejected-unavailable'),
        icon: Icons.cloud_off_outlined,
        title: 'Rejected by you',
        message: errorMessage!,
        actionLabel: 'Try again',
        onAction: onRetry,
      );
    }
    final groups = _groupByDay(papers);
    return Column(
      key: const ValueKey('audit-rejected-list'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 16, 20, 4),
          child: Text(
            'Rejected by you',
            style: TextStyle(
              fontSize: 22,
              fontWeight: FontWeight.w700,
              color: tokens.ink,
            ),
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 0, 20, 4),
          child: Text(
            '${papers.length} paper'
            '${papers.length == 1 ? '' : 's'} · last 7 days',
            style: TextStyle(fontSize: 12.5, color: tokens.inkSoft),
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 0, 20, 8),
          child: Text(
            'Rejected papers are not offered again.',
            style: TextStyle(fontSize: 12.5, color: tokens.inkSoft),
          ),
        ),
        if (groups.isEmpty)
          const AppEmptyState(
            key: ValueKey('audit-rejected-empty'),
            icon: Icons.inbox_outlined,
            title: 'No rejected papers',
            message: 'Papers you reject in the last seven days appear here.',
          ),
        for (final group in groups) ...<Widget>[
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 12, 20, 6),
            child: Row(
              children: <Widget>[
                Expanded(
                  child: Text(
                    _groupLabel(group.$1),
                    style: TextStyle(
                      fontSize: 13,
                      fontWeight: FontWeight.w700,
                      color: tokens.ink2,
                    ),
                  ),
                ),
                Text(
                  '${group.$2.length} rejected',
                  style: TextStyle(fontSize: 12, color: tokens.inkSoft),
                ),
              ],
            ),
          ),
          for (final paper in group.$2)
            AuditPaperCard(
              key: ValueKey('audit-rejected-${paper.id}'),
              title: paper.title,
              authors: paper.authors,
              category: paper.category,
              meta: paper.decidedAt == null
                  ? 'Rejected by you'
                  : 'Rejected by you · ${auditShortDate(paper.decidedAt!)}',
            ),
        ],
        const SizedBox(height: 24),
      ],
    );
  }

  String _groupLabel(DateTime date) =>
      date.year == 1970 ? 'Unknown date' : auditGroupDateLabel(date);

  List<(DateTime, List<RejectedPaper>)> _groupByDay(
    List<RejectedPaper> papers,
  ) {
    final grouped = <String, List<RejectedPaper>>{};
    final fallback = <RejectedPaper>[];
    for (final paper in papers) {
      final decidedAt = paper.decidedAt;
      if (decidedAt == null) {
        fallback.add(paper);
        continue;
      }
      final key = '${decidedAt.year}-${decidedAt.month}-${decidedAt.day}';
      grouped.putIfAbsent(key, () => <RejectedPaper>[]).add(paper);
    }
    final result = <(DateTime, List<RejectedPaper>)>[];
    for (final entry in grouped.entries) {
      final first = entry.value.first.decidedAt!;
      result.add((DateTime(first.year, first.month, first.day), entry.value));
    }
    if (fallback.isNotEmpty) {
      result.add((DateTime(1970), fallback));
    }
    result.sort((a, b) => b.$1.compareTo(a.$1));
    return result;
  }
}
