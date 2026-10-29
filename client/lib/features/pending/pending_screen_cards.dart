// Bagian dari pending_screen.dart: kartu paper dan lencana status Activity.
part of 'pending_screen.dart';

/// Kartu paper Activity dengan metadata, progres, dan aksi sesuai tab.
class _ActivityPaperCard extends StatelessWidget {
  const _ActivityPaperCard({
    required this.pending,
    required this.tab,
    required this.isProcessing,
    required this.isRetry,
    required this.formatTimeOnly,
    required this.formatTimestamp,
    required this.onOpenPaper,
    required this.onGenerate,
    required this.onViewProgress,
    required this.onOpenReport,
    required this.onShowFailure,
  });

  final PendingPaper pending;
  final PendingTab tab;
  final bool isProcessing;
  final bool isRetry;
  final String Function(DateTime) formatTimeOnly;
  final String Function(DateTime) formatTimestamp;
  final VoidCallback onOpenPaper;
  final VoidCallback onGenerate;
  final VoidCallback onViewProgress;
  final VoidCallback onOpenReport;
  final VoidCallback onShowFailure;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final paper = pending.paper;
    return Semantics(
      key: ValueKey('pending-semantic-${paper.id}'),
      container: true,
      label: '${paper.title}, ${paper.authors}, status ${_tabName(tab)}',
      child: Container(
        key: ValueKey('pending-card-${paper.id}'),
        margin: const EdgeInsets.only(bottom: 12),
        padding: const EdgeInsets.all(16),
        decoration: BoxDecoration(
          color: tokens.surface,
          border: Border.all(color: tokens.border),
          borderRadius: BorderRadius.circular(14),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Row(
              children: <Widget>[
                if (paper.category.isNotEmpty)
                  Flexible(
                    child: AppChip(
                      label: paper.category,
                      tone: AppChipTone.category,
                    ),
                  ),
                if (pending.formatLabel != null) ...<Widget>[
                  const SizedBox(width: 8),
                  Flexible(
                    child: Text(
                      pending.formatLabel!,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(fontSize: 12, color: tokens.inkSoft),
                    ),
                  ),
                ],
                const Spacer(),
                _ActivityStatusBadge(tab: tab),
              ],
            ),
            const SizedBox(height: 10),
            Text(
              paper.title,
              style: TextStyle(
                fontSize: 15,
                fontWeight: FontWeight.w600,
                height: 1.3,
                color: tokens.ink,
              ),
            ),
            const SizedBox(height: 4),
            Text(
              paper.authors,
              style: TextStyle(fontSize: 12.5, color: tokens.inkSoft),
            ),
            const SizedBox(height: 2),
            Text(
              'Added ${formatTimestamp(pending.deferredAtUtc)}',
              style: TextStyle(fontSize: 11.5, color: tokens.inkFaint),
            ),
            if (tab == PendingTab.processing) ...<Widget>[
              const SizedBox(height: 14),
              AppProgressSteps(
                steps: const <String>[
                  'Queue',
                  'Extraction',
                  'AI analysis',
                  'Complete',
                ],
                currentIndex: _progressIndex(pending),
                message: _progressMessage(pending),
              ),
            ] else if (tab == PendingTab.failed) ...<Widget>[
              const SizedBox(height: 12),
              Row(
                children: <Widget>[
                  Container(
                    key: const ValueKey('pending-failed-badge'),
                    padding: const EdgeInsets.symmetric(
                      horizontal: 8,
                      vertical: 5,
                    ),
                    decoration: BoxDecoration(
                      color: tokens.terracottaTint,
                      borderRadius: BorderRadius.circular(6),
                      border: Border.all(
                        color: tokens.terracotta.withValues(alpha: 0.3),
                      ),
                    ),
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: <Widget>[
                        Icon(
                          Icons.error_outline,
                          size: 13,
                          color: tokens.terracotta,
                        ),
                        const SizedBox(width: 5),
                        Text(
                          'Report failed',
                          style: TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w600,
                            color: tokens.terracottaText,
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 10),
              Text(
                pending.failureReason ??
                    'The AI step did not finish. Nothing was saved.',
                style: TextStyle(
                  fontSize: 12.5,
                  height: 1.45,
                  color: tokens.ink2,
                ),
              ),
            ],
            const SizedBox(height: 12),
            _buildActions(context),
          ],
        ),
      ),
    );
  }

  /// Menghitung langkah progres dari metadata job yang benar-benar tersedia.
  int _progressIndex(PendingPaper pending) {
    if (pending.reportId != null && pending.reportId!.isNotEmpty) return 3;
    final scheduled =
        pending.nextAttemptAt != null &&
        pending.nextAttemptAt!.isAfter(DateTime.now());
    if (scheduled) return 0;
    return 2;
  }

  /// Menyusun pesan progres dari waktu antrean atau pembaruan job nyata.
  String _progressMessage(PendingPaper pending) {
    final scheduled =
        pending.nextAttemptAt != null &&
        pending.nextAttemptAt!.isAfter(DateTime.now());
    if (scheduled) {
      return 'Next attempt ${formatTimeOnly(pending.nextAttemptAt!)}';
    }
    return 'Updated ${formatTimeOnly(pending.deferredAtUtc)}';
  }

  Widget _buildActions(BuildContext context) {
    if (tab == PendingTab.processing) {
      return Align(
        alignment: Alignment.centerRight,
        child: AppPrimaryButton(
          label: 'View progress',
          tone: AppButtonTone.secondary,
          onPressed: onViewProgress,
        ),
      );
    }
    if (tab == PendingTab.completed) {
      return Align(
        alignment: Alignment.centerRight,
        child: AppPrimaryButton(label: 'Open report', onPressed: onOpenReport),
      );
    }
    if (tab == PendingTab.failed) {
      return Wrap(
        spacing: 8,
        runSpacing: 8,
        children: <Widget>[
          AppPrimaryButton(
            key: ValueKey('pending-detail-${pending.paper.id}'),
            label: 'View details',
            compact: true,
            tone: AppButtonTone.secondary,
            onPressed: onShowFailure,
          ),
          AppPrimaryButton(
            key: ValueKey('pending-retry-${pending.paper.id}'),
            label: isProcessing ? 'Processing...' : 'Retry',
            compact: true,
            onPressed: isProcessing ? null : onGenerate,
          ),
        ],
      );
    }
    return Wrap(
      spacing: 8,
      runSpacing: 8,
      children: <Widget>[
        AppPrimaryButton(
          key: ValueKey('pending-open-${pending.paper.id}'),
          label: 'Open paper',
          tone: AppButtonTone.secondary,
          onPressed: onOpenPaper,
        ),
        AppPrimaryButton(
          key: ValueKey('pending-generate-${pending.paper.id}'),
          label: isProcessing
              ? 'Processing...'
              : (isRetry ? 'Retry' : 'Generate report'),
          onPressed: isProcessing ? null : onGenerate,
        ),
      ],
    );
  }

  String _tabName(PendingTab tab) => switch (tab) {
    PendingTab.processing => 'In progress',
    PendingTab.deferred => 'Deferred',
    PendingTab.completed => 'Completed',
    PendingTab.failed => 'Failed',
  };
}

/// Lencana status ringkas pada sudut kanan kartu aktivitas.
class _ActivityStatusBadge extends StatelessWidget {
  const _ActivityStatusBadge({required this.tab});

  final PendingTab tab;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final (label, color) = switch (tab) {
      PendingTab.processing => ('Processing', tokens.copper),
      PendingTab.deferred => ('Deferred', tokens.steel),
      PendingTab.completed => ('Completed', tokens.sage),
      PendingTab.failed => ('Failed', tokens.terracottaText),
    };
    return Text(
      label,
      style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: color),
    );
  }
}
