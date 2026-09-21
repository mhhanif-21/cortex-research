// Purpose: render deferred papers and explicit report-generation job states.
// Boundary: the screen triggers only the injected local/fake repository contract.

import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';

import '../../core/navigation/app_routes.dart';
import '../../core/theme/app_theme.dart';
import '../today/today_models.dart';
import 'pending_models.dart';
import 'pending_view_model.dart';

class PendingScreen extends StatefulWidget {
  const PendingScreen({
    super.key,
    required this.viewModel,
    this.onReportGenerationRequested,
    this.onExploreRequested,
    this.onNotificationsRequested,
  });

  final PendingViewModel viewModel;
  final void Function(String paperId, String jobId)?
  onReportGenerationRequested;
  final VoidCallback? onExploreRequested;
  final VoidCallback? onNotificationsRequested;

  @override
  State<PendingScreen> createState() => _PendingScreenState();
}

class _PendingScreenState extends State<PendingScreen> {
  PendingViewModel get viewModel => widget.viewModel;

  @override
  void initState() {
    super.initState();
    viewModel.addListener(_onStateChanged);
    viewModel.load();
  }

  @override
  void dispose() {
    viewModel.removeListener(_onStateChanged);
    super.dispose();
  }

  void _onStateChanged() {
    if (mounted) setState(() {});
  }

  // ── Helpers ────────────────────────────────────────────────────────────────

  String _formatTimeOnly(DateTime time) {
    final local = time.toLocal();
    final h = local.hour.toString().padLeft(2, '0');
    final min = local.minute.toString().padLeft(2, '0');
    return '$h:$min';
  }

  String _formatTimestamp(DateTime time) {
    final local = time.toLocal();
    const months = [
      'Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun',
      'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des',
    ];
    final mStr = (local.month >= 1 && local.month <= 12)
        ? months[local.month - 1]
        : local.month.toString();
    final h = local.hour.toString().padLeft(2, '0');
    final min = local.minute.toString().padLeft(2, '0');
    return '${local.day} $mStr ${local.year}, $h:$min';
  }

  String _tabLabel(PendingTab tab) {
    return switch (tab) {
      PendingTab.deferred => 'Tertunda',
      PendingTab.processing => 'Sedang Diproses',
      PendingTab.completed => 'Selesai',
    };
  }

  String _emptyMessage(PendingTab tab) {
    return switch (tab) {
      PendingTab.deferred =>
        'Belum ada paper tertunda. Buka Hari Ini untuk meninjau paper.',
      PendingTab.processing =>
        'Tidak ada paper yang sedang diproses saat ini.',
      PendingTab.completed =>
        'Belum ada laporan paper yang selesai dibuat.',
    };
  }

  String _jobTitle(ReportGenerationState state) {
    return switch (state) {
      ReportGenerationState.idle => 'Tidak ada tugas aktif',
      ReportGenerationState.processing => 'Sedang membuat laporan',
      ReportGenerationState.ready => 'Laporan siap',
      ReportGenerationState.quota => 'Kuota tidak tersedia',
      ReportGenerationState.failed => 'Pembuatan laporan gagal',
    };
  }

  IconData _jobIcon(ReportGenerationState state) {
    return switch (state) {
      ReportGenerationState.processing => Icons.hourglass_top,
      ReportGenerationState.ready => Icons.check_circle,
      ReportGenerationState.quota => Icons.schedule,
      ReportGenerationState.failed => Icons.error_outline,
      ReportGenerationState.idle => Icons.info_outline,
    };
  }

  // ── Build ──────────────────────────────────────────────────────────────────

  @override
  Widget build(BuildContext context) {
    final state = viewModel.state;
    return Scaffold(
      backgroundColor: AppColors.background,
      appBar: AppBar(
        title: const Text('Tertunda'),
        actions: <Widget>[
          IconButton(
            key: const ValueKey('pending-refresh-button'),
            tooltip: 'Perbarui',
            onPressed: viewModel.refresh,
            icon: const Icon(Icons.refresh),
          ),
          if (widget.onExploreRequested != null)
            IconButton(
              key: const ValueKey('explore-entry'),
              tooltip: 'Jelajahi',
              onPressed: widget.onExploreRequested,
              icon: const Icon(Icons.explore_outlined, size: 22),
            ),
          IconButton(
            key: const ValueKey('notification-bell'),
            tooltip: 'Notifikasi',
            onPressed: widget.onNotificationsRequested,
            icon: const Icon(Icons.notifications_outlined, size: 22),
          ),
          const SizedBox(width: 4),
        ],
      ),
      body: RefreshIndicator(
        color: AppColors.copper,
        backgroundColor: AppColors.surface2,
        onRefresh: viewModel.refresh,
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.fromLTRB(16, 16, 16, 32),
          children: <Widget>[
            // ── Segmented control ──────────────────────────────────────────
            _SegmentedControl(
              selected: state.currentTab,
              deferredCount: state.deferredPapers.length,
              processingCount: state.processingPapers.length,
              completedCount: state.completedPapers.length,
              onChanged: (tab) {
                if (tab != null) viewModel.setTab(tab);
              },
            ),
            const SizedBox(height: 14),

            // ── Job banner (non-idle generation state) ─────────────────────
            if (state.generationState != ReportGenerationState.idle) ...[
              _buildJobBanner(state),
              const SizedBox(height: 12),
            ],

            // ── Tab content ────────────────────────────────────────────────
            _buildContent(context, state),
          ],
        ),
      ),
    );
  }

  Widget _buildContent(BuildContext context, PendingViewState state) {
    if (state.syncState == PendingSyncState.loading && state.papers.isEmpty) {
      return const _EmptySlate(message: 'Memuat...');
    }
    if (state.papers.isEmpty) {
      return _EmptySlate(
        key: const ValueKey('pending-empty'),
        message: _emptyMessage(state.currentTab),
      );
    }
    return Column(
      children: state.papers
          .map((p) => _buildPaperCard(context, state, p))
          .toList(growable: false),
    );
  }

  // ── Job banner ─────────────────────────────────────────────────────────────

  Widget _buildJobBanner(PendingViewState state) {
    final canOpenJob =
        state.activePaperId != null &&
        state.jobId != null &&
        widget.onReportGenerationRequested != null;

    return Semantics(
      container: true,
      excludeSemantics: true,
      label: '${_jobTitle(state.generationState)}: ${state.message}',
      child: Container(
        key: const ValueKey('pending-job-banner'),
        decoration: BoxDecoration(
          color: AppColors.surface,
          border: Border.all(color: AppColors.border),
          borderRadius: BorderRadius.circular(14),
        ),
        child: ListTile(
          contentPadding:
              const EdgeInsets.symmetric(horizontal: 14, vertical: 4),
          leading: Icon(_jobIcon(state.generationState),
              color: AppColors.copper, size: 20),
          title: Text(
            _jobTitle(state.generationState),
            style: GoogleFonts.ibmPlexSans(
              fontSize: 13.5,
              fontWeight: FontWeight.w600,
              color: AppColors.ink,
            ),
          ),
          subtitle: state.message.isNotEmpty
              ? Text(
                  state.message,
                  style: GoogleFonts.ibmPlexSans(
                    fontSize: 12,
                    color: AppColors.inkSoft,
                  ),
                )
              : null,
          trailing: canOpenJob
              ? TextButton(
                  key: const ValueKey('pending-open-job'),
                  onPressed: () => widget.onReportGenerationRequested!(
                    state.activePaperId!,
                    state.jobId!,
                  ),
                  child: const Text('Lihat status'),
                )
              : null,
        ),
      ),
    );
  }

  // ── Paper card ─────────────────────────────────────────────────────────────

  Widget _buildPaperCard(
    BuildContext context,
    PendingViewState state,
    PendingPaper pending,
  ) {
    final paper = pending.paper;
    final isActive = state.activePaperId == paper.id;
    final isProcessing =
        isActive && state.generationState == ReportGenerationState.processing;
    final isRetry =
        isActive &&
        (state.generationState == ReportGenerationState.failed ||
            state.generationState == ReportGenerationState.quota) &&
        state.retryAllowed;

    return Semantics(
      key: ValueKey('pending-semantic-${paper.id}'),
      container: true,
      label:
          '${paper.title}, ${paper.authors}, status ${_tabLabel(state.currentTab)}',
      child: Container(
        key: ValueKey('pending-card-${paper.id}'),
        margin: const EdgeInsets.only(bottom: 12),
        decoration: BoxDecoration(
          color: AppColors.surface,
          border: Border.all(color: AppColors.border),
          borderRadius: BorderRadius.circular(14),
        ),
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              // Title in serif
              Text(
                paper.title,
                style: GoogleFonts.sourceSerif4(
                  fontSize: 15,
                  fontWeight: FontWeight.w600,
                  color: AppColors.ink,
                  height: 1.35,
                ),
              ),
              const SizedBox(height: 6),
              // Authors
              Text(
                'Penulis: ${paper.authors}',
                style: GoogleFonts.ibmPlexSans(
                  fontSize: 12.5,
                  color: AppColors.inkSoft,
                ),
              ),
              const SizedBox(height: 2),
              // Timestamp
              Text(
                'Waktu: ${_formatTimestamp(pending.deferredAtUtc)}',
                style: GoogleFonts.ibmPlexMono(
                  fontSize: 11.5,
                  color: AppColors.inkFaint,
                ),
              ),

              // Processing tab: step indicator
              if (state.currentTab == PendingTab.processing) ...[
                const SizedBox(height: 14),
                _StepIndicator(pending: pending),
                const SizedBox(height: 12),
              ] else
                const SizedBox(height: 12),

              // Actions
              _buildTabActions(
                  context, state, pending, isProcessing, isRetry),
            ],
          ),
        ),
      ),
    );
  }

  // ── Tab actions ────────────────────────────────────────────────────────────

  Widget _buildTabActions(
    BuildContext context,
    PendingViewState state,
    PendingPaper pending,
    bool isProcessing,
    bool isRetry,
  ) {
    final paper = pending.paper;

    // ── Processing tab ────────────────────────────────────────────────────
    if (state.currentTab == PendingTab.processing) {
      final isScheduled = pending.nextAttemptAt != null &&
          pending.nextAttemptAt!.isAfter(DateTime.now());
      return Row(
        children: <Widget>[
          _StatusBadge(
            isScheduled: isScheduled,
            pending: pending,
            formatTimeOnly: _formatTimeOnly,
          ),
          const Spacer(),
          FilledButton.tonal(
            style: FilledButton.styleFrom(
              backgroundColor: AppColors.steelTint,
              foregroundColor: AppColors.steel,
              textStyle: GoogleFonts.ibmPlexSans(
                fontSize: 13,
                fontWeight: FontWeight.w600,
              ),
              shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(10)),
              padding:
                  const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
            ),
            onPressed: () {
              if (widget.onReportGenerationRequested != null &&
                  pending.jobId != null) {
                widget.onReportGenerationRequested!(
                    paper.id, pending.jobId!);
              } else {
                Navigator.of(context).pushNamed(
                  AppRoutes.reportGenerate(paper.id),
                  arguments: pending.jobId,
                );
              }
            },
            child: const Text('Lihat Progres'),
          ),
        ],
      );
    }

    // ── Completed tab ─────────────────────────────────────────────────────
    if (state.currentTab == PendingTab.completed) {
      return Row(
        children: <Widget>[
          // "Laporan Siap" badge in sage
          Container(
            padding:
                const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
            decoration: BoxDecoration(
              color: AppColors.sageTint,
              borderRadius: BorderRadius.circular(6),
              border: Border.all(color: AppColors.sage.withOpacity(0.3)),
            ),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: <Widget>[
                const Icon(Icons.check_circle,
                    size: 13, color: AppColors.sage),
                const SizedBox(width: 5),
                Text(
                  'Laporan Siap',
                  style: GoogleFonts.ibmPlexSans(
                    fontSize: 12,
                    fontWeight: FontWeight.w600,
                    color: AppColors.sage,
                  ),
                ),
              ],
            ),
          ),
          const Spacer(),
          // "Buka Laporan" in Copper (FilledButton)
          FilledButton(
            style: FilledButton.styleFrom(
              backgroundColor: AppColors.copper,
              foregroundColor: AppColors.onCopper,
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(10),
              ),
            ),
            onPressed: () {
              final reportId = pending.reportId;
              if (reportId != null && reportId.isNotEmpty) {
                Navigator.of(context)
                    .pushNamed(AppRoutes.report(reportId));
              } else {
                Navigator.of(context).pushNamed(
                  AppRoutes.reportGenerate(paper.id),
                  arguments: pending.jobId,
                );
              }
            },
            child: const Text('Buka Laporan'),
          ),
        ],
      );
    }

    // ── Deferred / Pending tab ────────────────────────────────────────────
    return Wrap(
      spacing: 8,
      runSpacing: 8,
      children: <Widget>[
        OutlinedButton(
          key: ValueKey('pending-open-${paper.id}'),
          onPressed: () =>
              Navigator.of(context).pushNamed(AppRoutes.triage(paper.id)),
          child: const Text('Buka paper'),
        ),
        FilledButton(
          key: ValueKey('pending-generate-${paper.id}'),
          onPressed:
              isProcessing ? null : () => viewModel.generateReport(paper.id),
          child: Text(
            isProcessing
                ? 'Memproses...'
                : (isRetry ? 'Coba lagi' : 'Buat Laporan'),
          ),
        ),
      ],
    );
  }
}

// ══════════════════════════════════════════════════════════════════════════════
// Segmented control
// ══════════════════════════════════════════════════════════════════════════════

class _SegmentedControl extends StatelessWidget {
  const _SegmentedControl({
    required this.selected,
    required this.deferredCount,
    required this.processingCount,
    required this.completedCount,
    required this.onChanged,
  });

  final PendingTab selected;
  final int deferredCount;
  final int processingCount;
  final int completedCount;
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
            label: Text('Tertunda ($deferredCount)'),
            icon: const Icon(Icons.pause_circle_outline, size: 15),
          ),
          ButtonSegment<PendingTab>(
            value: PendingTab.processing,
            label: Text('Sedang Diproses ($processingCount)'),
            icon: const Icon(Icons.sync, size: 15),
          ),
          ButtonSegment<PendingTab>(
            value: PendingTab.completed,
            label: Text('Selesai ($completedCount)'),
            icon: const Icon(Icons.check_circle_outline, size: 15),
          ),
        ],
        selected: <PendingTab>{selected},
        onSelectionChanged: (s) => onChanged(s.isNotEmpty ? s.first : null),
        style: ButtonStyle(
          backgroundColor: WidgetStateProperty.resolveWith((states) {
            if (states.contains(WidgetState.selected)) {
              return AppColors.steel;
            }
            return Colors.transparent;
          }),
          foregroundColor: WidgetStateProperty.resolveWith((states) {
            if (states.contains(WidgetState.selected)) {
              return AppColors.onSteel;
            }
            return AppColors.inkSoft;
          }),
          overlayColor:
              WidgetStateProperty.all(AppColors.steel.withAlpha(20)),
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

// ══════════════════════════════════════════════════════════════════════════════
// Step indicator (Queued → Running → Done)
// ══════════════════════════════════════════════════════════════════════════════

class _StepIndicator extends StatelessWidget {
  const _StepIndicator({required this.pending});

  final PendingPaper pending;

  @override
  Widget build(BuildContext context) {
    final isScheduled = pending.nextAttemptAt != null &&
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
        BoxShadow(
          color: AppColors.copperTint,
          blurRadius: 6,
          spreadRadius: 1,
        ),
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

// ══════════════════════════════════════════════════════════════════════════════
// Status badge (Processing tab)
// ══════════════════════════════════════════════════════════════════════════════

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
          border: Border.all(color: AppColors.copper.withOpacity(0.3)),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: <Widget>[
            const Icon(Icons.schedule, size: 13, color: AppColors.copper),
            const SizedBox(width: 5),
            Text(
              'Antrean (${formatTimeOnly(pending.nextAttemptAt!)})',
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
        border: Border.all(color: AppColors.steel.withOpacity(0.3)),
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
            'Sedang Dianalisis',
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

// ══════════════════════════════════════════════════════════════════════════════
// Empty state slate
// ══════════════════════════════════════════════════════════════════════════════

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
