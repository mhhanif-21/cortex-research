// Bagian dari pending_screen.dart: widget tab, shortcut, dan state kosong Activity.
part of 'pending_screen.dart';

/// Membangun tab bar empat status aktivitas dengan lencana jumlah.
class _ActivityTabBar extends StatelessWidget {
  const _ActivityTabBar({
    required this.selected,
    required this.counts,
    required this.labelFor,
    required this.onSelect,
  });

  final PendingTab selected;
  final Map<PendingTab, int> counts;
  final String Function(PendingTab) labelFor;
  final ValueChanged<PendingTab> onSelect;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Container(
      padding: const EdgeInsets.all(4),
      decoration: BoxDecoration(
        color: tokens.surface,
        border: Border.all(color: tokens.border),
        borderRadius: BorderRadius.circular(14),
      ),
      child: Row(
        children: PendingTab.values
            .map((tab) {
              return Expanded(
                child: _ActivityTab(
                  tab: tab,
                  label: labelFor(tab),
                  count: counts[tab] ?? 0,
                  selected: tab == selected,
                  onTap: () => onSelect(tab),
                ),
              );
            })
            .toList(growable: false),
      ),
    );
  }
}

/// Satu tombol tab dengan state terpilih dan lencana jumlah item.
class _ActivityTab extends StatelessWidget {
  const _ActivityTab({
    required this.tab,
    required this.label,
    required this.count,
    required this.selected,
    required this.onTap,
  });

  final PendingTab tab;
  final String label;
  final int count;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Semantics(
      button: true,
      selected: selected,
      child: InkWell(
        key: ValueKey('activity-tab-${tab.name}'),
        onTap: onTap,
        borderRadius: BorderRadius.circular(10),
        child: Container(
          height: 44,
          alignment: Alignment.center,
          padding: const EdgeInsets.symmetric(horizontal: 6),
          decoration: BoxDecoration(
            color: selected ? tokens.surface2 : tokens.transparent,
            borderRadius: BorderRadius.circular(10),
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
                    fontSize: 12.5,
                    fontWeight: selected ? FontWeight.w700 : FontWeight.w600,
                    color: selected ? tokens.ink : tokens.inkSoft,
                  ),
                ),
              ),
              const SizedBox(width: 5),
              Container(
                constraints: const BoxConstraints(minWidth: 20),
                height: 20,
                padding: const EdgeInsets.symmetric(horizontal: 5),
                alignment: Alignment.center,
                decoration: BoxDecoration(
                  color: selected ? tokens.copper : tokens.surface2,
                  borderRadius: BorderRadius.circular(10),
                ),
                child: Text(
                  '$count',
                  style: TextStyle(
                    fontSize: 11.5,
                    fontWeight: FontWeight.w700,
                    color: selected ? tokens.onCopper : tokens.ink2,
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Kartu shortcut Explore dan Manual arXiv pada bagian atas Activity.
class _ActivityShortcuts extends StatelessWidget {
  const _ActivityShortcuts({
    required this.onCustomResearch,
    required this.onManualArxiv,
  });

  final VoidCallback onCustomResearch;
  final VoidCallback onManualArxiv;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: tokens.surface,
        border: Border.all(color: tokens.border),
        borderRadius: BorderRadius.circular(14),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(
            'Start a research task',
            style: TextStyle(
              fontSize: 16,
              fontWeight: FontWeight.w700,
              color: tokens.ink,
            ),
          ),
          const SizedBox(height: 10),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: <Widget>[
              AppPrimaryButton(
                key: const ValueKey('activity-custom-research'),
                label: 'Explore',
                icon: Icons.travel_explore,
                tone: AppButtonTone.secondary,
                onPressed: onCustomResearch,
              ),
              AppPrimaryButton(
                key: const ValueKey('activity-manual-arxiv'),
                label: 'Manual arXiv',
                icon: Icons.link,
                tone: AppButtonTone.secondary,
                onPressed: onManualArxiv,
              ),
            ],
          ),
        ],
      ),
    );
  }
}

/// State kosong global Activity sesuai board ActivityEmpty.
class _ActivityEmptyState extends StatelessWidget {
  const _ActivityEmptyState({
    required this.onAddPaper,
    required this.onOpenLibrary,
  });

  final VoidCallback onAddPaper;
  final VoidCallback onOpenLibrary;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Container(
      key: const ValueKey('activity-empty'),
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 8),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          const AppEmptyState(
            icon: Icons.insights,
            title: 'Nothing is generating',
            message:
                'Reports you start appear here while they are written. Finished reports move to Library.',
          ),
          const SizedBox(height: 4),
          AppPrimaryButton(
            label: 'Add a paper',
            onPressed: onAddPaper,
            expand: true,
          ),
          const SizedBox(height: 10),
          Center(
            child: TextButton(
              key: const ValueKey('activity-open-library'),
              onPressed: onOpenLibrary,
              style: TextButton.styleFrom(foregroundColor: tokens.steelText),
              child: const Text('Open Library'),
            ),
          ),
        ],
      ),
    );
  }
}

/// State kosong ringkas untuk satu tab yang tidak memiliki item.
class _ActivityTabEmpty extends StatelessWidget {
  const _ActivityTabEmpty({
    super.key,
    required this.tab,
    required this.message,
  });

  final PendingTab tab;
  final String message;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 28),
      decoration: BoxDecoration(
        color: tokens.surface,
        border: Border.all(color: tokens.border),
        borderRadius: BorderRadius.circular(14),
      ),
      child: Center(
        child: Text(
          message,
          textAlign: TextAlign.center,
          style: TextStyle(fontSize: 13.5, height: 1.5, color: tokens.inkSoft),
        ),
      ),
    );
  }
}
