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
    final tokens = _themeTokens(context);
    return Card(
      color: tokens.surface,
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
                color: tokens.ink,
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

// Step indicator (Queued → Running → Done)

class _StepIndicator extends StatelessWidget {
  const _StepIndicator({required this.pending});

  final PendingPaper pending;

  @override
  Widget build(BuildContext context) {
    final tokens = _themeTokens(context);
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
              color: isDone ? tokens.sage : tokens.border,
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
    final tokens = _themeTokens(context);
    final Color dotColor;
    final List<BoxShadow> shadows;

    if (isDone) {
      dotColor = tokens.sage;
      shadows = const [];
    } else if (isCurrent) {
      dotColor = tokens.copper;
      shadows = <BoxShadow>[
        BoxShadow(color: tokens.copperTint, blurRadius: 6, spreadRadius: 1),
      ];
    } else {
      dotColor = tokens.border;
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
              ? Icon(Icons.check, size: 8, color: tokens.onSage)
              : null,
        ),
        const SizedBox(height: 4),
        Text(
          label,
          style: GoogleFonts.ibmPlexMono(
            fontSize: 9.5,
            fontWeight: isCurrent ? FontWeight.w600 : FontWeight.w400,
            color: isCurrent
                ? tokens.copper
                : isDone
                ? tokens.sage
                : tokens.inkFaint,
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
    final tokens = _themeTokens(context);
    if (isScheduled) {
      return Container(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 5),
        decoration: BoxDecoration(
          color: tokens.copperTint,
          borderRadius: BorderRadius.circular(6),
          border: Border.all(color: tokens.copper.withValues(alpha: 0.3)),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: <Widget>[
            Icon(Icons.schedule, size: 13, color: tokens.copper),
            const SizedBox(width: 5),
            Text(
              'Queued for ${formatTimeOnly(pending.nextAttemptAt!)}',
              style: GoogleFonts.ibmPlexMono(
                fontSize: 11,
                fontWeight: FontWeight.w600,
                color: tokens.copper,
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
        color: tokens.steelTint,
        borderRadius: BorderRadius.circular(6),
        border: Border.all(color: tokens.steel.withValues(alpha: 0.3)),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          SizedBox(
            width: 12,
            height: 12,
            child: CircularProgressIndicator(
              strokeWidth: 2,
              color: tokens.steel,
            ),
          ),
          const SizedBox(width: 6),
          Text(
            'Analyzing',
            style: GoogleFonts.ibmPlexSans(
              fontSize: 12,
              fontWeight: FontWeight.w600,
              color: tokens.steel,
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
    final tokens = _themeTokens(context);
    return Container(
      key: const ValueKey('pending-failed-badge'),
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 5),
      decoration: BoxDecoration(
        color: tokens.terracottaTint,
        borderRadius: BorderRadius.circular(6),
        border: Border.all(color: tokens.terracotta.withValues(alpha: 0.3)),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          Icon(Icons.error_outline, size: 13, color: tokens.terracotta),
          const SizedBox(width: 5),
          Text(
            'Report failed',
            style: GoogleFonts.ibmPlexSans(
              fontSize: 12,
              fontWeight: FontWeight.w600,
              color: tokens.terracotta,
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
    final tokens = _themeTokens(context);
    return Container(
      margin: const EdgeInsets.only(top: 8),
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
          style: GoogleFonts.ibmPlexSans(
            fontSize: 13.5,
            color: tokens.inkSoft,
            height: 1.5,
          ),
        ),
      ),
    );
  }
}
