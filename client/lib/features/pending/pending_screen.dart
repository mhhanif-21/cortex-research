// Purpose: merender paper tertunda dan state job generasi laporan yang eksplisit.
// Layar hanya memicu kontrak repositori lokal/fake yang disuntikkan.

import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';

import '../../core/navigation/app_routes.dart';
import '../../core/theme/app_theme.dart';
import '../../core/utils/date_time.dart';
import '../../core/widgets/primary_navigation_shell.dart';
import '../../core/widgets/status_view.dart';
import 'pending_models.dart';
import 'pending_view_model.dart';
part 'pending_screen_widgets.dart';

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

  String _formatTimeOnly(DateTime time) => formatTimeHm(time.toLocal());

  String _formatTimestamp(DateTime time) =>
      formatDayMonthYearTime(time.toLocal());

  String _tabLabel(PendingTab tab) {
    return switch (tab) {
      PendingTab.deferred => 'Deferred',
      PendingTab.processing => 'Processing',
      PendingTab.completed => 'Completed',
      PendingTab.failed => 'Failed',
    };
  }

  String _emptyMessage(PendingTab tab) {
    return switch (tab) {
      PendingTab.deferred =>
        'No deferred papers yet. Review today’s papers to get started.',
      PendingTab.processing => 'No papers are processing right now.',
      PendingTab.completed => 'Completed reports will appear here.',
      PendingTab.failed => 'No failed reports. Your recent jobs are healthy.',
    };
  }

  String _jobTitle(ReportGenerationState state) {
    return switch (state) {
      ReportGenerationState.idle => 'No active job',
      ReportGenerationState.processing => 'Generating report',
      ReportGenerationState.ready => 'Report ready',
      ReportGenerationState.quota => 'Quota unavailable',
      ReportGenerationState.failed => 'Report generation failed',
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

  @override
  Widget build(BuildContext context) {
    final state = viewModel.state;
    return Scaffold(
      backgroundColor: AppColors.background,
      appBar: PrimaryTopBar(
        title: const Text('Activity'),
        onExploreRequested: widget.onExploreRequested,
        onNotificationsRequested: widget.onNotificationsRequested,
        actions: <Widget>[
          IconButton(
            key: const ValueKey('pending-refresh-button'),
            tooltip: 'Refresh',
            onPressed: viewModel.refresh,
            icon: const Icon(Icons.refresh),
          ),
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
            _ActivityShortcuts(
              onCustomResearch: () =>
                  Navigator.of(context).pushNamed(AppRoutes.explore),
              onManualArxiv: () =>
                  Navigator.of(context).pushNamed(AppRoutes.manualArxiv),
            ),
            const SizedBox(height: 14),
            _SegmentedControl(
              selected: state.currentTab,
              deferredCount: state.deferredPapers.length,
              processingCount: state.processingPapers.length,
              completedCount: state.completedPapers.length,
              failedCount: state.failedPapers.length,
              onChanged: (tab) {
                if (tab != null) viewModel.setTab(tab);
              },
            ),
            const SizedBox(height: 14),

            if (state.generationState != ReportGenerationState.idle) ...[
              _buildJobBanner(state),
              const SizedBox(height: 12),
            ],

            _buildContent(context, state),
          ],
        ),
      ),
    );
  }

  Widget _buildContent(BuildContext context, PendingViewState state) {
    if (state.syncState == PendingSyncState.loading && state.papers.isEmpty) {
      return const _EmptySlate(message: 'Loading activity…');
    }
    if (state.papers.isEmpty && state.syncState == PendingSyncState.failure) {
      return SizedBox(
        height: 260,
        child: StatusView(
          key: const ValueKey('pending-error'),
          label: 'Activity could not be loaded',
          message: state.message.isEmpty
              ? 'Try again when a connection is available.'
              : state.message,
          icon: Icons.cloud_off_outlined,
        ),
      );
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
          contentPadding: const EdgeInsets.symmetric(
            horizontal: 14,
            vertical: 4,
          ),
          leading: Icon(
            _jobIcon(state.generationState),
            color: AppColors.copper,
            size: 20,
          ),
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
                  child: const Text('View status'),
                )
              : null,
        ),
      ),
    );
  }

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
              Text(
                'By ${paper.authors}',
                style: GoogleFonts.ibmPlexSans(
                  fontSize: 12.5,
                  color: AppColors.inkSoft,
                ),
              ),
              const SizedBox(height: 2),
              Text(
                'Added ${_formatTimestamp(pending.deferredAtUtc)}',
                style: GoogleFonts.ibmPlexMono(
                  fontSize: 11.5,
                  color: AppColors.inkFaint,
                ),
              ),

              if (state.currentTab == PendingTab.processing) ...[
                const SizedBox(height: 14),
                _StepIndicator(pending: pending),
                const SizedBox(height: 12),
              ] else if (state.currentTab == PendingTab.failed) ...[
                const SizedBox(height: 12),
                const _FailedBadge(),
                const SizedBox(height: 12),
              ] else
                const SizedBox(height: 12),

              _buildTabActions(context, state, pending, isProcessing, isRetry),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildTabActions(
    BuildContext context,
    PendingViewState state,
    PendingPaper pending,
    bool isProcessing,
    bool isRetry,
  ) {
    final paper = pending.paper;

    if (state.currentTab == PendingTab.processing) {
      final isScheduled =
          pending.nextAttemptAt != null &&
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
                borderRadius: BorderRadius.circular(10),
              ),
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
            ),
            onPressed: () {
              if (widget.onReportGenerationRequested != null &&
                  pending.jobId != null) {
                widget.onReportGenerationRequested!(paper.id, pending.jobId!);
              } else {
                Navigator.of(context).pushNamed(
                  AppRoutes.reportGenerate(paper.id),
                  arguments: pending.jobId,
                );
              }
            },
            child: const Text('View progress'),
          ),
        ],
      );
    }

    if (state.currentTab == PendingTab.completed) {
      return Row(
        children: <Widget>[
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
            decoration: BoxDecoration(
              color: AppColors.sageTint,
              borderRadius: BorderRadius.circular(6),
              border: Border.all(color: AppColors.sage.withValues(alpha: 0.3)),
            ),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: <Widget>[
                const Icon(Icons.check_circle, size: 13, color: AppColors.sage),
                const SizedBox(width: 5),
                Text(
                  'Completed',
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
                Navigator.of(context).pushNamed(AppRoutes.report(reportId));
              } else {
                Navigator.of(context).pushNamed(
                  AppRoutes.reportGenerate(paper.id),
                  arguments: pending.jobId,
                );
              }
            },
            child: const Text('Open report'),
          ),
        ],
      );
    }

    if (state.currentTab == PendingTab.failed) {
      return Row(
        children: <Widget>[
          Expanded(
            child: Text(
              pending.nextAttemptAt != null
                  ? 'Next attempt: ${_formatTimestamp(pending.nextAttemptAt!)}'
                  : 'The report could not be generated.',
              style: GoogleFonts.ibmPlexSans(
                fontSize: 11.5,
                color: AppColors.inkFaint,
              ),
            ),
          ),
          const SizedBox(width: 8),
          FilledButton(
            key: ValueKey('pending-retry-${paper.id}'),
            onPressed: isProcessing
                ? null
                : () => viewModel.generateReport(paper.id),
            child: Text(isProcessing ? 'Processing…' : 'Retry'),
          ),
        ],
      );
    }

    return Wrap(
      spacing: 8,
      runSpacing: 8,
      children: <Widget>[
        OutlinedButton(
          key: ValueKey('pending-open-${paper.id}'),
          onPressed: () =>
              Navigator.of(context).pushNamed(AppRoutes.triage(paper.id)),
          child: const Text('Open paper'),
        ),
        FilledButton(
          key: ValueKey('pending-generate-${paper.id}'),
          onPressed: isProcessing
              ? null
              : () => viewModel.generateReport(paper.id),
          child: Text(
            isProcessing
                ? 'Processing…'
                : (isRetry ? 'Retry' : 'Generate report'),
          ),
        ),
      ],
    );
  }
}
