// Purpose: merender siklus hidup submit/poll/buka yang aman untuk satu job laporan.
// Polling digerakkan pengguna dan terbatas; layar tidak memanggil penyedia atau merender HTML sumber tak tepercaya.

import 'dart:async';

import 'package:flutter/material.dart';

import '../../core/navigation/app_routes.dart';
import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';
import '../../core/ui/app_overlays.dart';
import '../../core/ui/app_state_views.dart';
import '../../core/utils/date_time.dart';
import 'report_generation_view_model.dart';

class ReportGenerationScreen extends StatefulWidget {
  const ReportGenerationScreen({
    super.key,
    required this.viewModel,
    this.autoStart = false,
  });

  final ReportGenerationViewModel viewModel;
  final bool autoStart;

  @override
  State<ReportGenerationScreen> createState() => _ReportGenerationScreenState();
}

class _ReportGenerationScreenState extends State<ReportGenerationScreen>
    with WidgetsBindingObserver {
  ReportGenerationViewModel get viewModel => widget.viewModel;
  Timer? _pollingTimer;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    viewModel.addListener(_onStateChanged);
    if (viewModel.state.job != null) {
      unawaited(viewModel.refreshStatus().then((_) => _checkAutoPoll()));
    } else if (widget.autoStart) {
      unawaited(viewModel.submit().then((_) => _checkAutoPoll()));
    }
  }

  @override
  void dispose() {
    _pollingTimer?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    viewModel.removeListener(_onStateChanged);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed &&
        viewModel.state.job != null &&
        !viewModel.state.isStopped) {
      unawaited(viewModel.refreshStatus().then((_) => _checkAutoPoll()));
    }
  }

  /// Menjalankan polling 15 detik hanya untuk job aktif yang belum dihentikan.
  void _checkAutoPoll() {
    final generation = viewModel.state;
    final job = generation.job;
    if (job != null && !job.isTerminal && !generation.isStopped) {
      _pollingTimer ??= Timer.periodic(const Duration(seconds: 15), (timer) {
        if (!mounted) {
          timer.cancel();
          return;
        }
        final currentJob = viewModel.state.job;
        if (currentJob == null ||
            currentJob.isTerminal ||
            viewModel.state.isStopped) {
          timer.cancel();
          _pollingTimer = null;
        } else {
          viewModel.refreshStatus();
        }
      });
    } else {
      _pollingTimer?.cancel();
      _pollingTimer = null;
    }
  }

  void _onStateChanged() {
    _checkAutoPoll();
    if (mounted) setState(() {});
  }

  String _getCleanMessage(ReportGenerationViewState state) {
    if (state.isStopped) {
      return 'Tracking stopped on this phone. The job may still finish in Activity.';
    }
    String msg = state.message;
    if (msg.startsWith('Report generation stopped (')) {
      return 'Report generation stopped. Try again.';
    }
    return msg
        .replaceAll('processed by worker', 'being analyzed')
        .replaceAll('waiting for worker', 'waiting in queue')
        .replaceAll('Waiting for worker', 'Waiting in queue');
  }

  Future<void> _confirmStop() async {
    final confirmed = await showAppConfirmDialog(
      context,
      title: 'Stop this report?',
      message:
          'Stop tracking this report? The job may still finish in Activity. '
          'You can generate it again later.',
      confirmLabel: 'Stop report',
      cancelLabel: 'Keep going',
      destructive: true,
    );
    if (confirmed && mounted) viewModel.stopTracking();
  }

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final state = viewModel.state;
    final title = state.job?.paperTitle ?? 'Research report';
    final authors = state.job?.paperAuthors ?? const <String>[];
    final cleanMessage = _getCleanMessage(state);

    return Scaffold(
      backgroundColor: tokens.background,
      appBar: AppBar(
        title: const Text('Report generation'),
        backgroundColor: tokens.surface,
        foregroundColor: tokens.ink,
        surfaceTintColor: tokens.surface,
        elevation: 0,
      ),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(24, 16, 24, 32),
        children: <Widget>[
          Text(
            title,
            style: TextStyle(
              fontSize: 22,
              fontWeight: FontWeight.w700,
              height: 1.25,
              color: tokens.ink,
            ),
          ),
          if (authors.isNotEmpty) ...<Widget>[
            const SizedBox(height: 6),
            Text(
              authors.join(', '),
              style: TextStyle(fontSize: 14, color: tokens.inkSoft),
            ),
          ],
          const SizedBox(height: 18),
          Divider(color: tokens.border, height: 1),
          const SizedBox(height: 16),
          Row(
            children: <Widget>[
              Icon(
                _statusIcon(state.status),
                size: 18,
                color: _statusColor(tokens, state.status),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  _statusBadgeTitle(state.status),
                  style: TextStyle(
                    fontSize: 15,
                    fontWeight: FontWeight.w700,
                    color: _statusColor(tokens, state.status),
                  ),
                ),
              ),
              if (state.lastRefreshedAt != null)
                Text(
                  'Updated ${formatTimeHms(state.lastRefreshedAt!.toLocal())}',
                  style: TextStyle(fontSize: 12, color: tokens.inkSoft),
                ),
            ],
          ),
          const SizedBox(height: 18),
          if (!state.isOffline && state.job != null) ...<Widget>[
            AppProgressSteps(
              steps: const <String>[
                'Queue',
                'Extraction',
                'AI analysis',
                'Complete',
              ],
              currentIndex: _progressIndex(state),
              message: cleanMessage,
            ),
            const SizedBox(height: 18),
          ],
          Semantics(
            liveRegion: true,
            label: cleanMessage,
            child: AppStatusBanner(
              key: const ValueKey('report-generation-status'),
              tone: _bannerTone(state),
              message: cleanMessage,
            ),
          ),
          if (state.isOffline) ...<Widget>[
            const SizedBox(height: 12),
            const AppOfflineBanner(
              message:
                  'You are offline. Reconnect to generate. Your selection is kept on this device.',
            ),
            const SizedBox(height: 12),
            AppPrimaryButton(
              key: const ValueKey('report-generation-try-again'),
              label: 'Try again',
              icon: Icons.refresh,
              onPressed: state.job == null
                  ? viewModel.submit
                  : viewModel.refreshStatus,
              expand: true,
            ),
          ],
          if (state.isPartial) ...<Widget>[
            const SizedBox(height: 12),
            const AppStatusBanner(
              key: ValueKey('report-generation-partial'),
              tone: AppStatusTone.info,
              message:
                  'Part of this report could not be generated. The sections that succeeded are saved.',
            ),
          ],
          if (state.status == ReportGenerationViewStatus.retryable &&
              state.job?.attemptsToday != null) ...<Widget>[
            const SizedBox(height: 10),
            Text(
              'Attempts today: ${state.job!.attemptsToday}/${state.job!.maxAttemptsPerDay ?? 3}',
              style: TextStyle(fontSize: 12.5, color: tokens.inkSoft),
            ),
          ],
          const SizedBox(height: 20),
          ..._buildActions(context, state),
        ],
      ),
    );
  }

  List<Widget> _buildActions(
    BuildContext context,
    ReportGenerationViewState state,
  ) {
    final tokens = context.appThemeTokens;
    return <Widget>[
      if (state.canRegenerate)
        AppPrimaryButton(
          key: const ValueKey('report-generation-regenerate'),
          label: 'Generate report again',
          icon: Icons.refresh,
          onPressed: viewModel.regenerate,
          expand: true,
        )
      else if (state.status == ReportGenerationViewStatus.ready ||
          state.status == ReportGenerationViewStatus.unavailable)
        AppPrimaryButton(
          key: const ValueKey('report-generation-submit'),
          label: 'Generate report',
          onPressed: viewModel.submit,
          expand: true,
        ),
      if (state.canRetryNow) ...<Widget>[
        AppPrimaryButton(
          key: const ValueKey('report-generation-retry-now'),
          label: 'Retry now',
          icon: Icons.play_arrow,
          tone: AppButtonTone.secondary,
          onPressed: state.isRefreshing ? null : viewModel.retryNow,
          expand: true,
        ),
      ],
      AppPrimaryButton(
        key: const ValueKey('report-generation-refresh'),
        label: 'Refresh status',
        icon: Icons.sync,
        tone: AppButtonTone.secondary,
        loading: state.isRefreshing,
        onPressed:
            (state.job != null && !state.job!.isTerminal && !state.isStopped)
            ? viewModel.refreshStatus
            : null,
        expand: true,
      ),
      if (state.canOpenReport)
        AppPrimaryButton(
          key: const ValueKey('report-generation-open'),
          label: 'Open report',
          onPressed: () => Navigator.of(
            context,
          ).pushReplacementNamed(AppRoutes.report(state.job!.reportId!)),
          expand: true,
        ),
      const SizedBox(height: 6),
      Row(
        mainAxisAlignment: MainAxisAlignment.spaceBetween,
        children: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(context).maybePop(),
            style: TextButton.styleFrom(foregroundColor: tokens.steelText),
            child: const Text('Back to Activity'),
          ),
          if (state.canStop)
            TextButton(
              key: const ValueKey('report-generation-stop'),
              onPressed: _confirmStop,
              style: TextButton.styleFrom(
                foregroundColor: tokens.terracottaText,
              ),
              child: const Text('Stop report'),
            ),
        ],
      ),
    ];
  }

  /// Menghitung langkah progres dari state job yang benar-benar dilaporkan.
  int _progressIndex(ReportGenerationViewState state) {
    return switch (state.status) {
      ReportGenerationViewStatus.ready => 0,
      ReportGenerationViewStatus.submitting => 0,
      ReportGenerationViewStatus.queued => 0,
      ReportGenerationViewStatus.running => 2,
      ReportGenerationViewStatus.retryable => 1,
      ReportGenerationViewStatus.succeeded => 3,
      ReportGenerationViewStatus.failed => 2,
      ReportGenerationViewStatus.unavailable => 0,
      ReportGenerationViewStatus.offline => 0,
      ReportGenerationViewStatus.stopped => 2,
    };
  }

  AppStatusTone _bannerTone(ReportGenerationViewState state) {
    if (state.isOffline || state.isStopped) return AppStatusTone.info;
    return switch (state.status) {
      ReportGenerationViewStatus.succeeded => AppStatusTone.success,
      ReportGenerationViewStatus.failed ||
      ReportGenerationViewStatus.unavailable => AppStatusTone.error,
      _ => AppStatusTone.info,
    };
  }

  IconData _statusIcon(ReportGenerationViewStatus status) {
    return switch (status) {
      ReportGenerationViewStatus.ready => Icons.info_outline,
      ReportGenerationViewStatus.submitting => Icons.cloud_upload_outlined,
      ReportGenerationViewStatus.queued => Icons.hourglass_empty,
      ReportGenerationViewStatus.running => Icons.autorenew,
      ReportGenerationViewStatus.retryable => Icons.schedule,
      ReportGenerationViewStatus.succeeded => Icons.check_circle_outline,
      ReportGenerationViewStatus.failed => Icons.highlight_off,
      ReportGenerationViewStatus.unavailable => Icons.error_outline,
      ReportGenerationViewStatus.offline => Icons.cloud_off_outlined,
      ReportGenerationViewStatus.stopped => Icons.pause_circle_outline,
    };
  }

  Color _statusColor(AppThemeTokens tokens, ReportGenerationViewStatus status) {
    return switch (status) {
      ReportGenerationViewStatus.ready => tokens.steelText,
      ReportGenerationViewStatus.submitting => tokens.steelText,
      ReportGenerationViewStatus.queued => tokens.steelText,
      ReportGenerationViewStatus.running => tokens.copper,
      ReportGenerationViewStatus.retryable => tokens.copper,
      ReportGenerationViewStatus.succeeded => tokens.sageText,
      ReportGenerationViewStatus.failed => tokens.terracottaText,
      ReportGenerationViewStatus.unavailable => tokens.terracottaText,
      ReportGenerationViewStatus.offline => tokens.inkSoft,
      ReportGenerationViewStatus.stopped => tokens.inkSoft,
    };
  }

  String _statusBadgeTitle(ReportGenerationViewStatus status) {
    return switch (status) {
      ReportGenerationViewStatus.ready => 'Ready to generate',
      ReportGenerationViewStatus.submitting => 'Submitting request',
      ReportGenerationViewStatus.queued => 'Queued',
      ReportGenerationViewStatus.running => 'In progress',
      ReportGenerationViewStatus.retryable => 'Retry scheduled',
      ReportGenerationViewStatus.succeeded => 'Report complete',
      ReportGenerationViewStatus.failed => 'Generation stopped',
      ReportGenerationViewStatus.unavailable => 'Service unavailable',
      ReportGenerationViewStatus.offline => 'You are offline',
      ReportGenerationViewStatus.stopped => 'Tracking stopped',
    };
  }
}
