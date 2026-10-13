// Bagian dari pending_screen.dart: widget kontrol dan status layar.
part of 'pending_screen.dart';

class _ActivityShortcuts extends StatelessWidget {
  const _ActivityShortcuts({
    required this.onCustomResearch,
    required this.onManualArxiv,
  });

  final VoidCallback onCustomResearch;
  final VoidCallback onManualArxiv;

  @override
  Widget build(BuildContext context) {
    return Card(
      color: AppColors.surface,
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text(
              'Start a research task',
              style: GoogleFonts.sourceSerif4(
                fontSize: 17,
                fontWeight: FontWeight.w600,
                color: AppColors.ink,
              ),
            ),
            const SizedBox(height: 10),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: <Widget>[
                FilledButton.tonalIcon(
                  key: const ValueKey('activity-custom-research'),
                  onPressed: onCustomResearch,
                  icon: const Icon(Icons.travel_explore),
                  label: const Text('Create custom research'),
                ),
                OutlinedButton.icon(
                  key: const ValueKey('activity-manual-arxiv'),
                  onPressed: onManualArxiv,
                  icon: const Icon(Icons.link),
                  label: const Text('Use an arXiv link or ID'),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _SegmentedControl extends StatelessWidget {
  const _SegmentedControl({
    required this.selected,
    required this.deferredCount,
    required this.processingCount,
    required this.completedCount,
    required this.failedCount,
    required this.onChanged,
  });

  final PendingTab selected;
  final int deferredCount;
  final int processingCount;
  final int completedCount;
  final int failedCount;
  final ValueChanged<PendingTab?> onChanged;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(4),
      decoration: BoxDecoration(
        color: AppColors.surface2,
        borderRadius: BorderRadius.circular(11),
      ),
      child: SegmentedButton<PendingTab>(
        showSelectedIcon: false,
        segments: <ButtonSegment<PendingTab>>[
          ButtonSegment<PendingTab>(
            value: PendingTab.deferred,
            label: Text('Deferred ($deferredCount)'),
            icon: const Icon(Icons.pause_circle_outline, size: 15),
          ),
          ButtonSegment<PendingTab>(
            value: PendingTab.processing,
            label: Text('Processing ($processingCount)'),
            icon: const Icon(Icons.sync, size: 15),
          ),
          ButtonSegment<PendingTab>(
            value: PendingTab.completed,
            label: Text('Completed ($completedCount)'),
            icon: const Icon(Icons.check_circle_outline, size: 15),
          ),
          ButtonSegment<PendingTab>(
            value: PendingTab.failed,
            label: Text('Failed ($failedCount)'),
            icon: const Icon(Icons.error_outline, size: 15),
          ),
        ],
        selected: <PendingTab>{selected},
        onSelectionChanged: (s) => onChanged(s.isNotEmpty ? s.first : null),
        style: ButtonStyle(
          backgroundColor: WidgetStateProperty.resolveWith((states) {
            if (states.contains(WidgetState.selected)) {
              return AppColors.steel;
            }
            return AppColors.transparent;
          }),
          foregroundColor: WidgetStateProperty.resolveWith((states) {
            if (states.contains(WidgetState.selected)) {
              return AppColors.onSteel;
            }
            return AppColors.inkSoft;
          }),
          overlayColor: WidgetStateProperty.all(AppColors.steel.withAlpha(20)),
          side: WidgetStateProperty.all(BorderSide.none),
          shape: WidgetStateProperty.all(
            const RoundedRectangleBorder(
              borderRadius: BorderRadius.all(Radius.circular(8)),
            ),
          ),
          textStyle: WidgetStateProperty.all(
            GoogleFonts.ibmPlexSans(
              fontSize: 11.5,
              fontWeight: FontWeight.w600,
            ),
          ),
          iconSize: WidgetStateProperty.all(15),
          padding: WidgetStateProperty.all(
            const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
          ),
        ),
      ),
    );
  }
}

// Step indicator (Queued → Running → Done)

class _StepIndicator extends StatelessWidget {
  const _StepIndicator({required this.pending});

  final PendingPaper pending;

  @override
  Widget build(BuildContext context) {
    final isScheduled =
        pending.nextAttemptAt != null &&
        pending.nextAttemptAt!.isAfter(DateTime.now());

    // 0=Queued, 1=Running, 2=Done
    final int currentStep;
    if (pending.reportId != null && pending.reportId!.isNotEmpty) {
      currentStep = 2;
    } else if (isScheduled) {
      currentStep = 0;
    } else {
      currentStep = 1;
    }

    const labels = ['Queued', 'Running', 'Done'];

    return Row(
      children: List.generate(labels.length * 2 - 1, (i) {
        if (i.isOdd) {
          // Connecting bar
          final barIndex = i ~/ 2; // bar connects step barIndex → barIndex+1
          final isDone = currentStep > barIndex;
          return Expanded(
            child: Container(
              height: 2,
              color: isDone ? AppColors.sage : AppColors.border,
            ),
          );
        }

        final stepIndex = i ~/ 2;
        final isDone = currentStep > stepIndex;
        final isCurrent = currentStep == stepIndex;

        return _StepDot(
          label: labels[stepIndex],
          isDone: isDone,
          isCurrent: isCurrent,
        );
      }),
    );
  }
}

class _StepDot extends StatelessWidget {
  const _StepDot({
    required this.label,
    required this.isDone,
    required this.isCurrent,
  });

  final String label;
  final bool isDone;
  final bool isCurrent;

  @override
  Widget build(BuildContext context) {
    final Color dotColor;
    final List<BoxShadow> shadows;

    if (isDone) {
      dotColor = AppColors.sage;
      shadows = const [];
    } else if (isCurrent) {
      dotColor = AppColors.copper;
      shadows = const [
        BoxShadow(color: AppColors.copperTint, blurRadius: 6, spreadRadius: 1),
      ];
    } else {
      dotColor = AppColors.border;
      shadows = const [];
    }

    return Column(
      mainAxisSize: MainAxisSize.min,
      children: <Widget>[
        Container(
          width: 12,
          height: 12,
          decoration: BoxDecoration(
            shape: BoxShape.circle,
            color: dotColor,
            boxShadow: shadows,
          ),
          child: isDone
              ? const Icon(Icons.check, size: 8, color: AppColors.onSage)
              : null,
        ),
        const SizedBox(height: 4),
        Text(
          label,
          style: GoogleFonts.ibmPlexMono(
            fontSize: 9.5,
            fontWeight: isCurrent ? FontWeight.w600 : FontWeight.w400,
            color: isCurrent
                ? AppColors.copper
                : isDone
                ? AppColors.sage
                : AppColors.inkFaint,
          ),
        ),
      ],
    );
  }
}

// Status badge (Processing tab)

class _StatusBadge extends StatelessWidget {
  const _StatusBadge({
    required this.isScheduled,
    required this.pending,
    required this.formatTimeOnly,
  });

  final bool isScheduled;
  final PendingPaper pending;
  final String Function(DateTime) formatTimeOnly;

  @override
  Widget build(BuildContext context) {
    if (isScheduled) {
      return Container(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 5),
        decoration: BoxDecoration(
          color: AppColors.copperTint,
          borderRadius: BorderRadius.circular(6),
          border: Border.all(color: AppColors.copper.withValues(alpha: 0.3)),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: <Widget>[
            const Icon(Icons.schedule, size: 13, color: AppColors.copper),
            const SizedBox(width: 5),
            Text(
              'Queued for ${formatTimeOnly(pending.nextAttemptAt!)}',
              style: GoogleFonts.ibmPlexMono(
                fontSize: 11,
                fontWeight: FontWeight.w600,
                color: AppColors.copper,
              ),
            ),
          ],
        ),
      );
    }

    // Running — spinner
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 5),
      decoration: BoxDecoration(
        color: AppColors.steelTint,
        borderRadius: BorderRadius.circular(6),
        border: Border.all(color: AppColors.steel.withValues(alpha: 0.3)),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          const SizedBox(
            width: 12,
            height: 12,
            child: CircularProgressIndicator(
              strokeWidth: 2,
              color: AppColors.steel,
            ),
          ),
          const SizedBox(width: 6),
          Text(
            'Analyzing',
            style: GoogleFonts.ibmPlexSans(
              fontSize: 12,
              fontWeight: FontWeight.w600,
              color: AppColors.steel,
            ),
          ),
        ],
      ),
    );
  }
}

// Lencana kegagalan laporan pada tab Failed.

class _FailedBadge extends StatelessWidget {
  const _FailedBadge();

  @override
  Widget build(BuildContext context) {
    return Container(
      key: const ValueKey('pending-failed-badge'),
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 5),
      decoration: BoxDecoration(
        color: AppColors.terracottaTint,
        borderRadius: BorderRadius.circular(6),
        border: Border.all(color: AppColors.terracotta.withValues(alpha: 0.3)),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          const Icon(
            Icons.error_outline,
            size: 13,
            color: AppColors.terracotta,
          ),
          const SizedBox(width: 5),
          Text(
            'Report failed',
            style: GoogleFonts.ibmPlexSans(
              fontSize: 12,
              fontWeight: FontWeight.w600,
              color: AppColors.terracotta,
            ),
          ),
        ],
      ),
    );
  }
}

// Empty state slate

class _EmptySlate extends StatelessWidget {
  const _EmptySlate({super.key, required this.message});

  final String message;

  @override
  Widget build(BuildContext context) {
    return Container(
      margin: const EdgeInsets.only(top: 8),
      padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 28),
      decoration: BoxDecoration(
        color: AppColors.surface,
        border: Border.all(color: AppColors.border),
        borderRadius: BorderRadius.circular(14),
      ),
      child: Center(
        child: Text(
          message,
          textAlign: TextAlign.center,
          style: GoogleFonts.ibmPlexSans(
            fontSize: 13.5,
            color: AppColors.inkSoft,
            height: 1.5,
          ),
        ),
      ),
    );
  }
}
