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
      padding: const EdgeInsets.fromLTRB(20, 10, 20, 12),
      decoration: BoxDecoration(
        color: tokens.background,
        border: Border(bottom: BorderSide(color: tokens.border)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          LayoutBuilder(
            builder: (context, constraints) {
              final counter = Text(
                '$selectedCount selected',
                style: TextStyle(
                  fontWeight: FontWeight.w600,
                  color: tokens.ink,
                ),
              );
              final clear = AppTextLink(
                key: const ValueKey('core-today-clear-selection'),
                label: 'Clear',
                onPressed: generating ? null : onClear,
              );
              final generate = AppPrimaryButton(
                key: const ValueKey('core-today-generate'),
                label: generating
                    ? 'Generating...'
                    : selectedCount == 0
                    ? 'Generate'
                    : 'Generate $selectedCount',
                loading: generating,
                compact: true,
                onPressed: canGenerate ? onGenerate : null,
              );
              if (constraints.maxWidth < 330 ||
                  MediaQuery.textScalerOf(context).scale(14) > 20) {
                return Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Row(
                      children: [
                        Expanded(child: counter),
                        clear,
                      ],
                    ),
                    generate,
                  ],
                );
              }
              return Row(
                children: [
                  Expanded(child: counter),
                  clear,
                  const SizedBox(width: 10),
                  generate,
                ],
              );
            },
          ),
          if (actionMessage.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text(
                actionMessage,
                key: const ValueKey('core-today-action-status'),
                style: TextStyle(fontSize: 12.5, color: tokens.ink2),
              ),
            ),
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
class _TodayOfferRow extends StatefulWidget {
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

  /// Menyimpan perluasan abstrak tanpa mengubah pilihan paper.
  @override
  State<_TodayOfferRow> createState() => _TodayOfferRowState();
}

/// Memisahkan aksi baca abstrak dari pilihan generate batch.
class _TodayOfferRowState extends State<_TodayOfferRow> {
  bool _expanded = false;

  /// Menampilkan kartu sesuai state pilihan dan kelayakan server.
  @override
  Widget build(BuildContext context) {
    final paper = widget.paper;
    final tokens = context.appThemeTokens;
    final notice = translationStatusNotice(paper.translationStatus);
    final decision = _decisionActorLabel(paper);
    final status = _todayStatusLabel(paper.status);
    return Container(
      key: ValueKey('core-today-card-${paper.id}'),
      margin: const EdgeInsets.only(bottom: 14),
      decoration: BoxDecoration(
        color: widget.selected ? tokens.copperTint : tokens.surface,
        borderRadius: BorderRadius.circular(24),
        border: Border.all(
          color: widget.selected ? tokens.copper : tokens.border,
        ),
      ),
      child: InkWell(
        borderRadius: BorderRadius.circular(24),
        onTap: widget.selectable
            ? () => widget.onToggle(!widget.selected)
            : null,
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Checkbox(
                    key: ValueKey('core-today-select-${paper.id}'),
                    value: widget.selected,
                    onChanged: widget.selectable
                        ? (value) => widget.onToggle(value ?? false)
                        : null,
                  ),
                  Expanded(
                    child: Padding(
                      padding: const EdgeInsets.only(top: 6),
                      child: Text(
                        paper.title,
                        style: researchTitleStyle(
                          context,
                          size: 16,
                          height: 1.25,
                        ),
                      ),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 8),
              Text(
                _paperSubtitle(paper),
                style: TextStyle(
                  fontSize: 12,
                  height: 1.5,
                  color: tokens.inkSoft,
                ),
              ),
              const SizedBox(height: 8),
              Wrap(
                spacing: 6,
                runSpacing: 6,
                children: [
                  if (paper.category.isNotEmpty)
                    _OfferMetaChip(
                      label: paper.category,
                      tone: AppChipTone.category,
                    ),
                  if (paper.topic.isNotEmpty)
                    _OfferMetaChip(
                      label: paper.topic,
                      tone: AppChipTone.category,
                    ),
                  if (status != null)
                    _OfferMetaChip(label: status, tone: AppChipTone.status),
                  if (decision != null)
                    _OfferMetaChip(label: decision, tone: AppChipTone.status),
                ],
              ),
              if (paper.abstractText.isNotEmpty) ...[
                const SizedBox(height: 12),
                Text(
                  paper.abstractText,
                  maxLines: _expanded ? null : 2,
                  overflow: _expanded
                      ? TextOverflow.visible
                      : TextOverflow.ellipsis,
                  style: TextStyle(
                    fontSize: 13,
                    height: 1.6,
                    color: tokens.ink2,
                  ),
                ),
                Align(
                  alignment: Alignment.centerLeft,
                  child: AppTextLink(
                    key: ValueKey('offer-expand-${paper.id}'),
                    label: _expanded ? 'Show less' : 'Show more',
                    onPressed: () => setState(() => _expanded = !_expanded),
                  ),
                ),
              ],
              if (notice != null)
                Text(
                  notice,
                  style: TextStyle(fontSize: 12, color: tokens.inkSoft),
                ),
              if (widget.showReview)
                Align(
                  alignment: Alignment.centerRight,
                  child: AppTextLink(
                    key: ValueKey('core-today-review-${paper.id}'),
                    label: 'Review',
                    icon: Icons.open_in_new,
                    onPressed: widget.onReview,
                  ),
                ),
            ],
          ),
        ),
      ),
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
