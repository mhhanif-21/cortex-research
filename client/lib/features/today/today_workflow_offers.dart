// Bagian dari today_workflow_screen.dart: komponen permukaan tawaran dan state.
// Seluruh komponen memakai token tema melalui context.appThemeTokens.

part of '../core_workflows/core_workflow_screens.dart';

/// Skeleton konten Today selama pemuatan data berlangsung.
class _TodaySkeletonBody extends StatelessWidget {
  const _TodaySkeletonBody();

  @override
  Widget build(BuildContext context) => ListView(
    padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 20),
    children: const <Widget>[
      AppSkeleton(height: 12, width: 140, radius: 6),
      SizedBox(height: 10),
      AppSkeleton(height: 28, width: 110, radius: 8),
      SizedBox(height: 16),
      AppSkeleton(height: 180, radius: 20),
      SizedBox(height: 12),
      AppSkeletonList(rows: 3),
    ],
  );
}

/// Bilah aksi jumlah pilihan, clear, dan generate batch.
class _TodaySelectionBar extends StatelessWidget {
  const _TodaySelectionBar({
    required this.selectedCount,
    required this.generating,
    required this.canGenerate,
    required this.actionMessage,
    required this.onClear,
    required this.onGenerate,
  });

  final int selectedCount;
  final bool generating;
  final bool canGenerate;
  final String actionMessage;
  final VoidCallback onClear;
  final VoidCallback onGenerate;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Container(
      key: const ValueKey('core-today-selection-bar'),
      padding: const EdgeInsets.fromLTRB(16, 10, 16, 12),
      decoration: BoxDecoration(
        color: tokens.surface2,
        border: Border(bottom: BorderSide(color: tokens.border)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Row(
            children: <Widget>[
              Expanded(
                child: Text(
                  '$selectedCount selected',
                  style: TextStyle(
                    fontSize: 14,
                    fontWeight: FontWeight.w700,
                    color: tokens.ink,
                  ),
                ),
              ),
              AppTextLink(
                key: const ValueKey('core-today-clear-selection'),
                label: 'Clear',
                onPressed: generating ? null : onClear,
              ),
            ],
          ),
          const SizedBox(height: 6),
          AppPrimaryButton(
            key: const ValueKey('core-today-generate'),
            label: generating
                ? 'Generating...'
                : selectedCount == 0
                ? 'Generate'
                : 'Generate $selectedCount',
            icon: Icons.auto_awesome,
            loading: generating,
            expand: true,
            onPressed: canGenerate ? onGenerate : null,
          ),
          if (actionMessage.isNotEmpty) ...<Widget>[
            const SizedBox(height: 8),
            Text(
              actionMessage,
              key: const ValueKey('core-today-action-status'),
              style: TextStyle(fontSize: 12.5, color: tokens.ink2),
            ),
          ],
        ],
      ),
    );
  }
}

/// Daftar tawaran yang dapat dipilih beserta state read-only.
class _TodayOffersSection extends StatelessWidget {
  const _TodayOffersSection({
    required this.localDate,
    required this.offers,
    required this.canSelect,
    required this.selectionMessage,
    required this.selectedIds,
    required this.onToggle,
    required this.onReview,
  });

  final String localDate;
  final List<WorkflowPaper> offers;
  final bool canSelect;
  final String selectionMessage;
  final Set<String> selectedIds;
  final void Function(String paperId, bool selected) onToggle;
  final ValueChanged<String> onReview;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: <Widget>[
      Text(
        'Select papers · $localDate',
        key: const ValueKey('core-today-selection-date'),
        style: Theme.of(context).textTheme.titleMedium,
      ),
      if (!canSelect)
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 8),
          child: Text(
            selectionMessage,
            key: const ValueKey('daily-list-read-only'),
          ),
        ),
      const SizedBox(height: 8),
      ...offers.map(
        (paper) => _TodayOfferRow(
          paper: paper,
          selected: selectedIds.contains(paper.id),
          selectable: canSelect,
          showReview: canSelect,
          onToggle: (selected) => onToggle(paper.id, selected),
          onReview: () => onReview(paper.id),
        ),
      ),
    ],
  );
}

/// Baris tawaran memakai AppListRow dengan metadata, status, dan aksi Review.
class _TodayOfferRow extends StatelessWidget {
  const _TodayOfferRow({
    required this.paper,
    required this.selected,
    required this.selectable,
    required this.showReview,
    required this.onToggle,
    required this.onReview,
  });

  final WorkflowPaper paper;
  final bool selected;
  final bool selectable;
  final bool showReview;
  final ValueChanged<bool> onToggle;
  final VoidCallback onReview;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final translationNotice = translationStatusNotice(paper.translationStatus);
    final statusLabel = _todayStatusLabel(paper.status);
    final decisionLabel = _decisionActorLabel(paper);
    final meta = <Widget>[
      if (paper.category.isNotEmpty)
        _OfferMetaChip(label: paper.category, tone: AppChipTone.category),
      if (paper.topic.isNotEmpty)
        _OfferMetaChip(label: paper.topic, tone: AppChipTone.category),
      if (statusLabel != null)
        _OfferMetaChip(label: statusLabel, tone: AppChipTone.status),
      if (decisionLabel != null)
        _OfferMetaChip(label: decisionLabel, tone: AppChipTone.status),
      if (translationNotice != null)
        Text(
          translationNotice,
          style: TextStyle(
            fontSize: 12,
            fontStyle: FontStyle.italic,
            color: tokens.inkSoft,
          ),
        ),
    ];
    return AppListRow(
      key: ValueKey('core-today-card-${paper.id}'),
      selected: selected,
      leading: Checkbox(
        key: ValueKey('core-today-select-${paper.id}'),
        value: selected,
        onChanged: selectable ? (value) => onToggle(value ?? false) : null,
      ),
      title: paper.title,
      subtitle: _paperSubtitle(paper),
      meta: meta.isEmpty
          ? null
          : Wrap(
              spacing: 6,
              runSpacing: 6,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: meta,
            ),
      trailing: showReview
          ? AppTextLink(
              key: ValueKey('core-today-review-${paper.id}'),
              label: 'Review',
              icon: Icons.open_in_new,
              onPressed: onReview,
            )
          : null,
      onTap: selectable ? () => onToggle(!selected) : null,
    );
  }
}

/// State kosong tawaran dengan aksi cepat Activity, Explore, dan Library.
class _TodayEmptyOffers extends StatelessWidget {
  const _TodayEmptyOffers({
    required this.onActivity,
    required this.onExplore,
    required this.onLibrary,
  });

  final VoidCallback onActivity;
  final VoidCallback onExplore;
  final VoidCallback onLibrary;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        const SizedBox(height: 8),
        Align(
          alignment: Alignment.centerLeft,
          child: Container(
            width: 56,
            height: 56,
            decoration: BoxDecoration(
              color: tokens.surface2,
              shape: BoxShape.circle,
            ),
            child: Icon(Icons.inbox_outlined, size: 26, color: tokens.inkSoft),
          ),
        ),
        const SizedBox(height: 16),
        Text(
          'No offers today',
          style: TextStyle(
            fontSize: 22,
            fontWeight: FontWeight.w700,
            color: tokens.ink,
          ),
        ),
        const SizedBox(height: 8),
        Text(
          'There are no daily offers for this date.',
          style: TextStyle(fontSize: 14, height: 1.5, color: tokens.ink2),
        ),
        const SizedBox(height: 20),
        AppPrimaryButton(
          label: 'Explore new papers',
          icon: Icons.explore_outlined,
          expand: true,
          onPressed: onExplore,
        ),
        const SizedBox(height: 10),
        AppPrimaryButton(
          label: 'Open Activity',
          icon: Icons.schedule,
          tone: AppButtonTone.secondary,
          expand: true,
          onPressed: onActivity,
        ),
        const SizedBox(height: 10),
        AppPrimaryButton(
          label: 'Open Library',
          icon: Icons.menu_book_outlined,
          tone: AppButtonTone.secondary,
          expand: true,
          onPressed: onLibrary,
        ),
      ],
    );
  }
}

/// Chip metadata tawaran yang memotong label panjang agar tidak meluber.
/// Dipakai karena AppChip tidak menyusutkan teks di dalam kolom baris yang sempit.
class _OfferMetaChip extends StatelessWidget {
  /// Membuat chip ringkas dengan label yang dapat terpotong elipsis.
  const _OfferMetaChip({required this.label, required this.tone});

  final String label;
  final AppChipTone tone;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final isCategory = tone == AppChipTone.category;
    return Container(
      height: 24,
      padding: isCategory
          ? const EdgeInsets.symmetric(horizontal: 8)
          : EdgeInsets.zero,
      decoration: BoxDecoration(
        color: isCategory ? tokens.surface2 : tokens.transparent,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: tokens.transparent),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          Flexible(
            child: Text(
              label,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(
                fontSize: isCategory ? 11.5 : 12.5,
                fontWeight: FontWeight.w600,
                color: isCategory ? tokens.ink2 : tokens.inkSoft,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// Label aksi keputusan paper untuk kartu tawaran; null bila belum diputuskan.
String? _decisionActorLabel(WorkflowPaper paper) {
  final actor = switch (paper.decisionActor) {
    'user' => 'you',
    'llm' => 'LLM',
    _ => null,
  };
  if (actor == null || paper.decision == 'undecided') return null;
  final decision = switch (paper.decision) {
    'selected' => 'Selected',
    'rejected' => 'Rejected',
    'skipped' => 'Skipped',
    _ => 'Decided',
  };
  return '$decision by $actor';
}

/// Label status berbahasa Inggris untuk kartu Today; null bila belum ditriase.
String? _todayStatusLabel(String status) {
  return switch (status) {
    'accepted' || 'report_ready' => 'Accepted',
    'processing' => 'Processing',
    'rejected' => 'Rejected',
    'deferred' => 'Deferred',
    'report_failed' => 'Failed',
    _ => null,
  };
}
