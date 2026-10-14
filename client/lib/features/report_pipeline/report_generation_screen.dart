// Purpose: merender siklus hidup submit/poll/buka yang aman untuk satu job laporan.
// Polling digerakkan pengguna dan terbatas; layar ini tidak memanggil penyedia, memeriksa artefak privat, atau merender HTML sumber tak tepercaya.

import 'dart:async';

import 'package:flutter/material.dart';

import '../../core/navigation/app_routes.dart';
import '../../core/theme/app_theme.dart';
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
    if (state == AppLifecycleState.resumed && viewModel.state.job != null) {
      unawaited(viewModel.refreshStatus().then((_) => _checkAutoPoll()));
    }
  }

  void _checkAutoPoll() {
    final job = viewModel.state.job;
    if (job != null && !job.isTerminal) {
      _pollingTimer ??= Timer.periodic(const Duration(seconds: 15), (timer) {
        if (!mounted) {
          timer.cancel();
          return;
        }
        final currentJob = viewModel.state.job;
        if (currentJob == null || currentJob.isTerminal) {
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
    String msg = state.message;
    if (msg.startsWith('Report generation stopped (')) {
      return 'Report generation stopped. Try again.';
    }
    return msg
        .replaceAll('processed by worker', 'being analyzed')
        .replaceAll('waiting for worker', 'waiting in queue')
        .replaceAll('Waiting for worker', 'Waiting in queue');
  }

  @override
  Widget build(BuildContext context) {
    final state = viewModel.state;
    final title = state.job?.paperTitle ?? 'Research report';
    final authors = state.job?.paperAuthors ?? const <String>[];
    final cleanMessage = _getCleanMessage(state);
    final colors = Theme.of(context).colorScheme;

    return Scaffold(
      appBar: AppBar(title: const Text('Report generation')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: <Widget>[
          Text(title, style: Theme.of(context).textTheme.headlineSmall),
          if (authors.isNotEmpty) ...[
            const SizedBox(height: 4),
            Text(
              'Authors: ${authors.join(", ")}',
              style: Theme.of(context).textTheme.bodyMedium,
            ),
          ],
          const SizedBox(height: 16),
          _buildProcessStepper(state.status),
          const SizedBox(height: 16),
          Semantics(
            liveRegion: true,
            label: cleanMessage,
            child: Card(
              elevation: 1,
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(12),
              ),
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Icon(
                          _statusIcon(state.status),
                          color: _statusColor(context, state.status),
                          size: 20,
                        ),
                        const SizedBox(width: 8),
                        Text(
                          _statusBadgeTitle(state.status),
                          style: TextStyle(
                            fontWeight: FontWeight.bold,
                            color: _statusColor(context, state.status),
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 8),
                    Text(
                      cleanMessage,
                      key: const ValueKey('report-generation-status'),
                      style: Theme.of(context).textTheme.bodyLarge,
                    ),
                    if (state.status == ReportGenerationViewStatus.running ||
                        state.status ==
                            ReportGenerationViewStatus.submitting) ...[
                      const SizedBox(height: 12),
                      const LinearProgressIndicator(),
                    ],
                    if (state.lastRefreshedAt != null) ...[
                      const SizedBox(height: 8),
                      Text(
                        'Last updated: ${_formatTime(state.lastRefreshedAt!)}',
                        style: Theme.of(context).textTheme.bodySmall?.copyWith(
                          color: colors.onSurfaceVariant,
                        ),
                      ),
                    ],
                    if (state.status == ReportGenerationViewStatus.retryable &&
                        state.job?.attemptsToday != null) ...[
                      const SizedBox(height: 6),
                      Text(
                        'Attempts today: ${state.job!.attemptsToday}/${state.job!.maxAttemptsPerDay ?? 3}',
                        style: Theme.of(context).textTheme.bodySmall,
                      ),
                    ],
                  ],
                ),
              ),
            ),
          ),
          const SizedBox(height: 16),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: <Widget>[
              if (state.canRegenerate)
                FilledButton.icon(
                  key: const ValueKey('report-generation-regenerate'),
                  onPressed: viewModel.regenerate,
                  icon: const Icon(Icons.refresh),
                  label: const Text('Generate report again'),
                )
              else if (state.status == ReportGenerationViewStatus.ready ||
                  state.status == ReportGenerationViewStatus.unavailable)
                FilledButton(
                  key: const ValueKey('report-generation-submit'),
                  onPressed: viewModel.submit,
                  child: const Text('Generate report'),
                ),
              if (state.canRetryNow)
                FilledButton.tonalIcon(
                  key: const ValueKey('report-generation-retry-now'),
                  onPressed: state.isRefreshing ? null : viewModel.retryNow,
                  icon: const Icon(Icons.play_arrow),
                  label: const Text('Retry now'),
                ),
              OutlinedButton.icon(
                key: const ValueKey('report-generation-refresh'),
                onPressed:
                    (state.job != null &&
                        !state.job!.isTerminal &&
                        !state.isRefreshing)
                    ? viewModel.refreshStatus
                    : null,
                icon: state.isRefreshing
                    ? const SizedBox(
                        width: 16,
                        height: 16,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    : const Icon(Icons.sync, size: 18),
                label: const Text('Refresh status'),
              ),
              if (state.canOpenReport)
                FilledButton.tonal(
                  key: const ValueKey('report-generation-open'),
                  onPressed: () => Navigator.of(context).pushReplacementNamed(
                    AppRoutes.report(state.job!.reportId!),
                  ),
                  child: const Text('Open report'),
                ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _buildProcessStepper(ReportGenerationViewStatus status) {
    final colors = Theme.of(context).colorScheme;
    final successColor = _successColor(context);
    final onSuccessColor = _onSuccessColor(context);
    int activeStep = 0;
    if (status == ReportGenerationViewStatus.queued ||
        status == ReportGenerationViewStatus.submitting) {
      activeStep = 0;
    } else if (status == ReportGenerationViewStatus.running) {
      activeStep = 2;
    } else if (status == ReportGenerationViewStatus.succeeded) {
      activeStep = 3;
    } else if (status == ReportGenerationViewStatus.retryable ||
        status == ReportGenerationViewStatus.failed) {
      activeStep = 1;
    }

    final steps = const [
      ('Queue', 'Waiting to start'),
      ('Extraction', 'Text, tables and equations'),
      ('AI analysis', 'Research synthesis'),
      ('Complete', 'Report ready'),
    ];

    return Card(
      elevation: 0,
      color: Theme.of(
        context,
      ).colorScheme.surfaceContainerHighest.withValues(alpha: 0.4),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 14, horizontal: 12),
        child: Row(
          children: List.generate(steps.length * 2 - 1, (index) {
            if (index.isOdd) {
              final stepIndex = index ~/ 2;
              final isPassed = stepIndex < activeStep;
              return Expanded(
                child: Container(
                  height: 2,
                  color: isPassed ? successColor : colors.outline,
                ),
              );
            }
            final stepIndex = index ~/ 2;
            final isCurrent = stepIndex == activeStep;
            final isPassed = stepIndex < activeStep;

            Color circleColor = colors.outline;
            Color iconColor = colors.onSurfaceVariant;
            IconData icon = Icons.circle;

            if (isPassed ||
                (stepIndex == 3 &&
                    status == ReportGenerationViewStatus.succeeded)) {
              circleColor = successColor;
              iconColor = onSuccessColor;
              icon = Icons.check;
            } else if (isCurrent) {
              if (status == ReportGenerationViewStatus.failed) {
                circleColor = colors.error;
                iconColor = colors.onError;
                icon = Icons.error_outline;
              } else if (status == ReportGenerationViewStatus.retryable) {
                circleColor = colors.primary;
                iconColor = colors.onPrimary;
                icon = Icons.access_time;
              } else {
                circleColor = colors.primary;
                iconColor = colors.onPrimary;
                icon = Icons.hourglass_top;
              }
            }

            return Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                CircleAvatar(
                  radius: 13,
                  backgroundColor: circleColor,
                  child: Icon(icon, size: 14, color: iconColor),
                ),
                const SizedBox(height: 4),
                Text(
                  steps[stepIndex].$1,
                  style: Theme.of(context).textTheme.labelSmall?.copyWith(
                    fontWeight: isCurrent ? FontWeight.bold : FontWeight.normal,
                    color: isCurrent
                        ? colors.primary
                        : (isPassed
                              ? colors.onSurface
                              : colors.onSurfaceVariant),
                  ),
                ),
              ],
            );
          }),
        ),
      ),
    );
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
    };
  }

  Color _statusColor(BuildContext context, ReportGenerationViewStatus status) {
    final colors = Theme.of(context).colorScheme;
    return switch (status) {
      ReportGenerationViewStatus.ready => colors.secondary,
      ReportGenerationViewStatus.submitting => colors.secondary,
      ReportGenerationViewStatus.queued => colors.secondary,
      ReportGenerationViewStatus.running => colors.secondary,
      ReportGenerationViewStatus.retryable => colors.primary,
      ReportGenerationViewStatus.succeeded => _successColor(context),
      ReportGenerationViewStatus.failed => colors.error,
      ReportGenerationViewStatus.unavailable => colors.error,
    };
  }

  /// Mengambil warna sukses dari token aktif atau skema tema bawaan.
  Color _successColor(BuildContext context) =>
      Theme.of(context).extension<AppThemeTokens>()?.sage ??
      Theme.of(context).colorScheme.tertiary;

  /// Mengambil warna kontras sukses dari token aktif atau skema tema bawaan.
  Color _onSuccessColor(BuildContext context) =>
      Theme.of(context).extension<AppThemeTokens>()?.onSage ??
      Theme.of(context).colorScheme.onTertiary;

  String _statusBadgeTitle(ReportGenerationViewStatus status) {
    return switch (status) {
      ReportGenerationViewStatus.ready => 'Ready to generate',
      ReportGenerationViewStatus.submitting => 'Submitting request',
      ReportGenerationViewStatus.queued => 'Queued',
      ReportGenerationViewStatus.running => 'Processing',
      ReportGenerationViewStatus.retryable => 'Retry scheduled',
      ReportGenerationViewStatus.succeeded => 'Report complete',
      ReportGenerationViewStatus.failed => 'Generation stopped',
      ReportGenerationViewStatus.unavailable => 'Service unavailable',
    };
  }

  String _formatTime(DateTime time) => formatTimeHms(time.toLocal());
}
