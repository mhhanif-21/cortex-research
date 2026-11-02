// Purpose: merender Activity sebagai shell tab dengan banner job dan detail kegagalan.
// Layar menjalankan aksi melalui kontrak repositori yang diinjeksi oleh runtime.

import 'dart:async';
import 'package:flutter/material.dart';
import '../../core/ui/research_design.dart';
import '../../core/ui/research_task_actions.dart';

import '../../core/navigation/app_routes.dart';
import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';
import '../../core/ui/app_state_views.dart';
import '../../core/utils/date_time.dart';
import '../../core/widgets/primary_navigation_shell.dart';
import 'pending_failed_detail.dart';
import 'pending_models.dart';
import 'pending_view_model.dart';
part 'pending_screen_cards.dart';
part 'pending_screen_sections.dart';
part 'pending_screen_widgets.dart';

/// Menampilkan tiga tab aktivitas: deferred, in progress, dan failed.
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
    with WidgetsBindingObserver, _PendingScreenSections {
  Timer? _statusTimer;
  bool _foreground = true;
  @override
  PendingViewModel get viewModel => widget.viewModel;

  PendingTab _selectedTab = PendingTab.processing;

  @override
  void initState() {
    super.initState();
    viewModel.addListener(_onStateChanged);
    viewModel.load();
    WidgetsBinding.instance.addObserver(this);
    if (viewModel.repository is PendingJobTrackingRepository) {
      _statusTimer = Timer.periodic(const Duration(seconds: 5), (_) {
        if (_foreground &&
            mounted &&
            (viewModel.state.processingPapers.isNotEmpty ||
                viewModel.state.generationState ==
                    ReportGenerationState.processing)) {
          unawaited(viewModel.refresh());
        }
      });
    }
  }

  @override
  void dispose() {
    _statusTimer?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    viewModel.removeListener(_onStateChanged);
    super.dispose();
  }

  /// Menyegarkan status setelah aplikasi kembali digunakan.
  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    _foreground = state == AppLifecycleState.resumed;
    if (_foreground) unawaited(viewModel.refresh());
  }

  void _onStateChanged() {
    if (mounted) setState(() {});
  }

  @override
  String _formatTimestamp(DateTime time) =>
      formatDayMonthYearTime(time.toLocal());

  @override
  String _formatTimeOnly(DateTime time) => formatTimeHm(time.toLocal());

  @override
  String _tabLabel(PendingTab tab) {
    return switch (tab) {
      PendingTab.deferred => 'Deferred',
      PendingTab.processing => 'Processing',
      PendingTab.completed => 'Completed',
      PendingTab.failed => 'Failed',
    };
  }

  void _selectTab(PendingTab tab) {
    if (_selectedTab == tab) return;
    setState(() => _selectedTab = tab);
    viewModel.setTab(tab);
  }

  @override
  void _openFailedDetail(PendingPaper pending) {
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => FailedDetailScreen(
          pending: pending,
          onRetry: () => viewModel.generateReport(pending.paper.id),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final state = viewModel.state;
    return Scaffold(
      backgroundColor: tokens.background,
      appBar: PrimaryTopBar(
        title: const Text('Activity'),
        eyebrow: 'Research queue',
        onNotificationsRequested: widget.onNotificationsRequested,
      ),
      body: RefreshIndicator(
        color: tokens.copper,
        backgroundColor: tokens.surface2,
        onRefresh: viewModel.refresh,
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 32),
          children: <Widget>[
            _ActivityTabBar(
              selected: _selectedTab,
              labelFor: _tabLabel,
              onSelect: _selectTab,
            ),
            const SizedBox(height: 14),
            if (state.generationState != ReportGenerationState.idle) ...[
              _buildJobBanner(context, state),
              const SizedBox(height: 12),
            ],
            _ActivityShortcuts(
              onCustomResearch: _openExplore,
              onManualArxiv: _openManualArxiv,
            ),
            const SizedBox(height: 12),
            if (_isCompletelyEmpty(state))
              _ActivityEmptyState(
                onAddPaper: _openManualArxiv,
                onOpenLibrary: _openLibrary,
              )
            else
              _buildTabContent(context, state, _selectedTab),
          ],
        ),
      ),
    );
  }

  void _openExplore() {
    final callback = widget.onExploreRequested;
    if (callback != null) {
      callback();
      return;
    }
    Navigator.of(context).pushNamed(AppRoutes.explore);
  }

  void _openManualArxiv() =>
      Navigator.of(context).pushNamed(AppRoutes.manualArxiv);

  void _openLibrary() => Navigator.of(context).pushNamed(AppRoutes.library);

  Widget _buildJobBanner(BuildContext context, PendingViewState state) {
    final tokens = context.appThemeTokens;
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
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
        decoration: BoxDecoration(
          color: tokens.surface,
          border: Border.all(color: tokens.border),
          borderRadius: BorderRadius.circular(14),
        ),
        child: Row(
          children: <Widget>[
            Icon(
              _jobIcon(state.generationState),
              color: tokens.copper,
              size: 20,
            ),
            const SizedBox(width: 10),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(
                    _jobTitle(state.generationState),
                    style: TextStyle(
                      fontSize: 13.5,
                      fontWeight: FontWeight.w600,
                      color: tokens.ink,
                    ),
                  ),
                  if (state.message.isNotEmpty)
                    Text(
                      state.message,
                      style: TextStyle(fontSize: 12, color: tokens.inkSoft),
                    ),
                ],
              ),
            ),
            if (canOpenJob)
              TextButton(
                key: const ValueKey('pending-open-job'),
                onPressed: () => widget.onReportGenerationRequested!(
                  state.activePaperId!,
                  state.jobId!,
                ),
                child: const Text('View status'),
              ),
          ],
        ),
      ),
    );
  }
}
