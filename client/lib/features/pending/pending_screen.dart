// Purpose: merender paper tertunda dan state job generasi laporan yang eksplisit.
// Layar menjalankan aksi melalui kontrak repositori yang diinjeksi oleh runtime.

import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';

import '../../core/navigation/app_routes.dart';
import '../../core/theme/app_appearance.dart';
import '../../core/theme/app_theme_tokens.dart';
import '../../core/utils/date_time.dart';
import '../../core/widgets/primary_navigation_shell.dart';
import '../../core/widgets/status_view.dart';
import 'pending_models.dart';
import 'pending_view_model.dart';
part 'pending_screen_sections.dart';
part 'pending_screen_widgets.dart';

/// Mengambil token aktif dengan fallback sesuai kecerahan tema widget test.
AppThemeTokens _themeTokens(BuildContext context) {
  final theme = Theme.of(context);
  return theme.extension<AppThemeTokens>() ??
      AppThemeTokens.forMode(
        theme.brightness == Brightness.light
            ? AppThemeMode.light
            : AppThemeMode.dark,
      );
}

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

class _PendingScreenState extends State<PendingScreen>
    with _PendingScreenSections {
  @override
  PendingViewModel get viewModel => widget.viewModel;
  @override
  final Set<String> _expandedSections = <String>{
    'in-progress',
    'needs-attention',
    'completed',
  };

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

  @override
  String _tabLabel(PendingTab tab) {
    return switch (tab) {
      PendingTab.deferred => 'Deferred',
      PendingTab.processing => 'Processing',
      PendingTab.completed => 'Completed',
      PendingTab.failed => 'Failed',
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
    final tokens = _themeTokens(context);
    return Scaffold(
      backgroundColor: tokens.background,
      appBar: PrimaryTopBar(
        title: const Text('Activity'),
        onNotificationsRequested: widget.onNotificationsRequested,
      ),
      body: RefreshIndicator(
        color: tokens.copper,
        backgroundColor: tokens.surface2,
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
            if (state.generationState != ReportGenerationState.idle) ...[
              _buildJobBanner(context, state),
              const SizedBox(height: 12),
            ],

            _buildContent(context, state),
          ],
        ),
      ),
    );
  }

  Widget _buildJobBanner(BuildContext context, PendingViewState state) {
    final tokens = _themeTokens(context);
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
          color: tokens.surface,
          border: Border.all(color: tokens.border),
          borderRadius: BorderRadius.circular(14),
        ),
        child: ListTile(
          contentPadding: const EdgeInsets.symmetric(
            horizontal: 14,
            vertical: 4,
          ),
          leading: Icon(
            _jobIcon(state.generationState),
            color: tokens.copper,
            size: 20,
          ),
          title: Text(
            _jobTitle(state.generationState),
            style: GoogleFonts.ibmPlexSans(
              fontSize: 13.5,
              fontWeight: FontWeight.w600,
              color: tokens.ink,
            ),
          ),
          subtitle: state.message.isNotEmpty
              ? Text(
                  state.message,
                  style: GoogleFonts.ibmPlexSans(
                    fontSize: 12,
                    color: tokens.inkSoft,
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

  @override
  Widget _buildPaperCard(
    BuildContext context,
    PendingViewState state,
    PendingPaper pending,
    PendingTab tab,
  ) {
    final tokens = _themeTokens(context);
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
      label: '${paper.title}, ${paper.authors}, status ${_tabLabel(tab)}',
      child: Container(
        key: ValueKey('pending-card-${paper.id}'),
        margin: const EdgeInsets.only(bottom: 12),
        decoration: BoxDecoration(
          color: tokens.surface,
          border: Border.all(color: tokens.border),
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
                  color: tokens.ink,
                  height: 1.35,
                ),
              ),
              const SizedBox(height: 6),
              Text(
                'By ${paper.authors}',
                style: GoogleFonts.ibmPlexSans(
                  fontSize: 12.5,
                  color: tokens.inkSoft,
                ),
              ),
              const SizedBox(height: 2),
              Text(
                'Added ${_formatTimestamp(pending.deferredAtUtc)}',
                style: GoogleFonts.ibmPlexMono(
                  fontSize: 11.5,
                  color: tokens.inkFaint,
                ),
              ),

              if (tab == PendingTab.processing) ...[
                const SizedBox(height: 14),
                _StepIndicator(pending: pending),
                const SizedBox(height: 12),
              ] else if (tab == PendingTab.failed) ...[
                const SizedBox(height: 12),
                const _FailedBadge(),
                const SizedBox(height: 12),
              ] else
                const SizedBox(height: 12),

              _buildTabActions(
                context,
                state,
                pending,
                tab,
                isProcessing,
                isRetry,
              ),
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
    PendingTab tab,
    bool isProcessing,
    bool isRetry,
  ) {
    final tokens = _themeTokens(context);
    final paper = pending.paper;

    if (tab == PendingTab.processing) {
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
              backgroundColor: tokens.steelTint,
              foregroundColor: tokens.steel,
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

    if (tab == PendingTab.completed) {
      return Row(
        children: <Widget>[
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
            decoration: BoxDecoration(
              color: tokens.sageTint,
              borderRadius: BorderRadius.circular(6),
              border: Border.all(color: tokens.sage.withValues(alpha: 0.3)),
            ),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: <Widget>[
                Icon(Icons.check_circle, size: 13, color: tokens.sage),
                const SizedBox(width: 5),
                Text(
                  'Completed',
                  style: GoogleFonts.ibmPlexSans(
                    fontSize: 12,
                    fontWeight: FontWeight.w600,
                    color: tokens.sage,
                  ),
                ),
              ],
            ),
          ),
          const Spacer(),
          FilledButton(
            style: FilledButton.styleFrom(
              backgroundColor: tokens.copper,
              foregroundColor: tokens.onCopper,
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

    if (tab == PendingTab.failed) {
      return Row(
        children: <Widget>[
          Expanded(
            child: Text(
              pending.nextAttemptAt != null
                  ? 'Next attempt: ${_formatTimestamp(pending.nextAttemptAt!)}'
                  : 'The report could not be generated.',
              style: GoogleFonts.ibmPlexSans(
                fontSize: 11.5,
                color: _themeTokens(context).inkFaint,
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
