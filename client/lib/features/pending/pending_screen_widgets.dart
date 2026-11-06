// Bagian dari pending_screen.dart: widget tab, indikator status, dan state kosong Activity.
part of 'pending_screen.dart';

/// Membangun tab bar tiga status aktivitas tanpa lencana jumlah.
class _ActivityTabBar extends StatelessWidget {
  const _ActivityTabBar({
    required this.selected,
    required this.state,
    required this.labelFor,
    required this.onSelect,
  });

  final PendingTab selected;
  final PendingViewState state;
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
      child: LayoutBuilder(
        builder: (context, constraints) {
          final scale = MediaQuery.textScalerOf(context).scale(13) / 13;
          final width = scale > 1.5 ? 150.0 : constraints.maxWidth / 3;
          return SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: IntrinsicHeight(
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  for (final tab in const [
                    PendingTab.deferred,
                    PendingTab.processing,
                    PendingTab.failed,
                  ])
                    SizedBox(
                      width: width,
                      child: _ActivityTab(
                        tab: tab,
                        label: labelFor(tab),
                        selected: tab == selected,
                        hasItems: switch (tab) {
                          PendingTab.deferred =>
                            state.deferredPapers.isNotEmpty,
                          PendingTab.processing =>
                            state.processingPapers.isNotEmpty,
                          PendingTab.failed => state.failedPapers.isNotEmpty,
                          PendingTab.completed => false,
                        },
                        onTap: () => onSelect(tab),
                      ),
                    ),
                ],
              ),
            ),
          );
        },
      ),
    );
  }
}

/// Satu tab dengan titik pemberitahuan saat daftar status berisi item.
class _ActivityTab extends StatelessWidget {
  const _ActivityTab({
    required this.tab,
    required this.label,
    required this.selected,
    required this.hasItems,
    required this.onTap,
  });

  final PendingTab tab;
  final String label;
  final bool selected;
  final bool hasItems;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Semantics(
      button: true,
      selected: selected,
      label: hasItems ? 'Items available' : null,
      child: InkWell(
        key: ValueKey('activity-tab-${tab.name}'),
        onTap: onTap,
        borderRadius: BorderRadius.circular(10),
        child: Container(
          constraints: const BoxConstraints(minHeight: 48),
          alignment: Alignment.center,
          padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 10),
          decoration: BoxDecoration(
            color: selected ? tokens.surface2 : tokens.transparent,
            borderRadius: BorderRadius.circular(10),
          ),
          child: Stack(
            clipBehavior: Clip.none,
            children: [
              Text(
                label,
                maxLines: 1,
                softWrap: false,
                style: TextStyle(
                  fontSize: 12.5,
                  fontWeight: selected ? FontWeight.w700 : FontWeight.w600,
                  color: selected ? tokens.ink : tokens.inkSoft,
                ),
              ),
              if (hasItems)
                Positioned(
                  top: -3,
                  right: -8,
                  child: ExcludeSemantics(
                    child: Container(
                      key: ValueKey('activity-status-dot-${tab.name}'),
                      width: 6,
                      height: 6,
                      decoration: BoxDecoration(
                        color: Theme.of(context).colorScheme.error,
                        shape: BoxShape.circle,
                      ),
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
