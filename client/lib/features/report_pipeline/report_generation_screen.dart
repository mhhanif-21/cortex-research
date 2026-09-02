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

  @override
  Widget build(BuildContext context) {
    final state = viewModel.state;
    return Scaffold(
      appBar: AppBar(title: const Text('Buat report')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: <Widget>[
          const Text(
            'Report single-paper v2',
            style: TextStyle(fontSize: 22, fontWeight: FontWeight.bold),
          ),
          const SizedBox(height: 8),
          Text('Paper: ${viewModel.paperId}'),
          const SizedBox(height: 16),
          Semantics(
            liveRegion: true,
            label: state.message,
            child: Card(
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      state.message,
                      key: const ValueKey('report-generation-status'),
                      style: const TextStyle(fontSize: 15),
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
                  ],
                ),
              ),
            ),
          ),
          if (state.job != null) ...<Widget>[
            Text('Pipeline: ${state.job!.pipelineVersion}'),
            Text('Job: ${state.job!.jobId}'),
            if (state.job!.attemptsToday != null)
              Text('Percobaan hari ini: ${state.job!.attemptsToday}/${state.job!.maxAttemptsPerDay ?? 3}'),
          ],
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
                  label: const Text('Buat ulang report'),
                )
              else
                FilledButton(
                  key: const ValueKey('report-generation-submit'),
                  onPressed:
                      state.status == ReportGenerationViewStatus.ready ||
                          state.status == ReportGenerationViewStatus.unavailable
                      ? viewModel.submit
                      : null,
                  child: const Text('Buat report'),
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
                  child: const Text('Buka report'),
                ),
            ],
          ),
        ],
      ),
    );
  }

  String _formatTime(DateTime time) {
    final local = time.toLocal();
    final hour = local.hour.toString().padLeft(2, '0');
    final minute = local.minute.toString().padLeft(2, '0');
    final second = local.second.toString().padLeft(2, '0');
    return '$hour:$minute:$second';
  }
}
