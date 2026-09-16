// Purpose: render the safe submit/poll/open lifecycle for one report job.
// Boundary: polling is user-driven and bounded; this screen does not call
// providers, inspect private artifacts, or render untrusted source HTML.

import 'dart:async';

import 'package:flutter/material.dart';

import '../../core/navigation/app_routes.dart';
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
    if (msg.startsWith('Gagal (')) {
      return 'Pembuatan laporan terhenti. Silakan coba lagi.';
    }
    return msg
        .replaceAll('diproses oleh worker', 'sedang dianalisis')
        .replaceAll('menunggu giliran worker', 'menunggu giliran')
        .replaceAll('Menunggu worker', 'Menunggu Giliran')
        .replaceAll('Menunggu Worker', 'Menunggu Giliran');
  }

  @override
  Widget build(BuildContext context) {
    final state = viewModel.state;
    final title = state.job?.paperTitle ?? 'Laporan Analisis Riset';
    final authors = state.job?.paperAuthors ?? const <String>[];
    final cleanMessage = _getCleanMessage(state);

    return Scaffold(
      appBar: AppBar(title: const Text('Status Pembuatan Laporan')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: <Widget>[
          Text(
            title,
            style: const TextStyle(fontSize: 18, fontWeight: FontWeight.bold),
          ),
          if (authors.isNotEmpty) ...[
            const SizedBox(height: 4),
            Text(
              'Penulis: ${authors.join(", ")}',
              style: TextStyle(color: Colors.grey.shade700, fontSize: 13),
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
              shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Icon(
                          _statusIcon(state.status),
                          color: _statusColor(state.status),
                          size: 20,
                        ),
                        const SizedBox(width: 8),
                        Text(
                          _statusBadgeTitle(state.status),
                          style: TextStyle(
                            fontWeight: FontWeight.bold,
                            color: _statusColor(state.status),
                            fontSize: 14,
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 8),
                    Text(
                      cleanMessage,
                      key: const ValueKey('report-generation-status'),
                      style: const TextStyle(fontSize: 14),
                    ),
                    if (state.status == ReportGenerationViewStatus.running ||
                        state.status == ReportGenerationViewStatus.submitting) ...[
                      const SizedBox(height: 12),
                      const LinearProgressIndicator(),
                    ],
                    if (state.lastRefreshedAt != null) ...[
                      const SizedBox(height: 8),
                      Text(
                        'Terakhir diperbarui: ${_formatTime(state.lastRefreshedAt!)}',
                        style: Theme.of(context).textTheme.bodySmall?.copyWith(
                              color: Colors.grey.shade600,
                            ),
                      ),
                    ],
                    if (state.status == ReportGenerationViewStatus.retryable &&
                        state.job?.attemptsToday != null) ...[
                      const SizedBox(height: 6),
                      Text(
                        'Percobaan hari ini: ${state.job!.attemptsToday}/${state.job!.maxAttemptsPerDay ?? 3}',
                        style: TextStyle(color: Colors.grey.shade600, fontSize: 12),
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
                  label: const Text('Buat Ulang Laporan'),
                )
              else if (state.status == ReportGenerationViewStatus.ready ||
                       state.status == ReportGenerationViewStatus.unavailable)
                FilledButton(
                  key: const ValueKey('report-generation-submit'),
                  onPressed: viewModel.submit,
                  child: const Text('Buat Laporan'),
                ),
              if (state.canRetryNow)
                FilledButton.tonalIcon(
                  key: const ValueKey('report-generation-retry-now'),
                  onPressed: state.isRefreshing ? null : viewModel.retryNow,
                  icon: const Icon(Icons.play_arrow),
                  label: const Text('Coba sekarang'),
                ),
              OutlinedButton.icon(
                key: const ValueKey('report-generation-refresh'),
                onPressed: (state.job != null && !state.job!.isTerminal && !state.isRefreshing)
                    ? viewModel.refreshStatus
                    : null,
                icon: state.isRefreshing
                    ? const SizedBox(
                        width: 16,
                        height: 16,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    : const Icon(Icons.sync, size: 18),
                label: const Text('Perbarui status'),
              ),
              if (state.canOpenReport)
                FilledButton.tonal(
                  key: const ValueKey('report-generation-open'),
                  onPressed: () => Navigator.of(context).pushReplacementNamed(
                    AppRoutes.report(state.job!.reportId!),
                  ),
                  child: const Text('Buka Laporan'),
                ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _buildProcessStepper(ReportGenerationViewStatus status) {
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
      ('Antrean', 'Menunggu Giliran'),
      ('Ekstraksi', 'Teks, tabel & rumus'),
      ('Analisis AI', 'Sintesis ilmiah'),
      ('Selesai', 'Laporan siap'),
    ];

    return Card(
      elevation: 0,
      color: Theme.of(context).colorScheme.surfaceContainerHighest.withValues(alpha: 0.4),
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
                  color: isPassed ? Colors.green : Colors.grey.shade300,
                ),
              );
            }
            final stepIndex = index ~/ 2;
            final isCurrent = stepIndex == activeStep;
            final isPassed = stepIndex < activeStep;

            Color circleColor = Colors.grey.shade300;
            Color iconColor = Colors.grey.shade600;
            IconData icon = Icons.circle;

            if (isPassed || (stepIndex == 3 && status == ReportGenerationViewStatus.succeeded)) {
              circleColor = Colors.green;
              iconColor = Colors.white;
              icon = Icons.check;
            } else if (isCurrent) {
              if (status == ReportGenerationViewStatus.failed) {
                circleColor = Colors.red;
                iconColor = Colors.white;
                icon = Icons.error_outline;
              } else if (status == ReportGenerationViewStatus.retryable) {
                circleColor = Colors.orange;
                iconColor = Colors.white;
                icon = Icons.access_time;
              } else {
                circleColor = Theme.of(context).colorScheme.primary;
                iconColor = Colors.white;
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
                  style: TextStyle(
                    fontSize: 11,
                    fontWeight: isCurrent ? FontWeight.bold : FontWeight.normal,
                    color: isCurrent
                        ? Theme.of(context).colorScheme.primary
                        : (isPassed ? Colors.black87 : Colors.grey.shade500),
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

  Color _statusColor(ReportGenerationViewStatus status) {
    return switch (status) {
      ReportGenerationViewStatus.ready => Colors.blueGrey,
      ReportGenerationViewStatus.submitting => Colors.blue,
      ReportGenerationViewStatus.queued => Colors.indigo,
      ReportGenerationViewStatus.running => Colors.blue.shade700,
      ReportGenerationViewStatus.retryable => Colors.orange.shade800,
      ReportGenerationViewStatus.succeeded => Colors.green.shade700,
      ReportGenerationViewStatus.failed => Colors.red.shade700,
      ReportGenerationViewStatus.unavailable => Colors.red.shade800,
    };
  }

  String _statusBadgeTitle(ReportGenerationViewStatus status) {
    return switch (status) {
      ReportGenerationViewStatus.ready => 'Siap Diproses',
      ReportGenerationViewStatus.submitting => 'Mengirim Permintaan',
      ReportGenerationViewStatus.queued => 'Dalam Antrean',
      ReportGenerationViewStatus.running => 'Sedang Diproses',
      ReportGenerationViewStatus.retryable => 'Menunggu Jadwal Ulang',
      ReportGenerationViewStatus.succeeded => 'Laporan Selesai',
      ReportGenerationViewStatus.failed => 'Proses Terhenti',
      ReportGenerationViewStatus.unavailable => 'Layanan Belum Siap',
    };
  }

  String _formatTime(DateTime time) {
    final local = time.toLocal();
    final hour = local.hour.toString().padLeft(2, '0');
    final minute = local.minute.toString().padLeft(2, '0');
    final second = local.second.toString().padLeft(2, '0');
    return '$hour:$minute:$second';
  }
}
