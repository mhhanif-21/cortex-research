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

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    viewModel.addListener(_onStateChanged);
    if (viewModel.state.job != null) {
      unawaited(viewModel.refreshStatus());
    } else if (widget.autoStart) {
      unawaited(viewModel.submit());
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    viewModel.removeListener(_onStateChanged);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed && viewModel.state.job != null) {
      unawaited(viewModel.refreshStatus());
    }
  }

  void _onStateChanged() {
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
                child: Text(
                  state.message,
                  key: const ValueKey('report-generation-status'),
                ),
              ),
            ),
          ),
          if (state.job != null) ...<Widget>[
            Text('Pipeline: ${state.job!.pipelineVersion}'),
            Text('Job: ${state.job!.jobId}'),
          ],
          const SizedBox(height: 16),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: <Widget>[
              FilledButton(
                key: const ValueKey('report-generation-submit'),
                onPressed:
                    state.status == ReportGenerationViewStatus.ready ||
                        state.status == ReportGenerationViewStatus.unavailable
                    ? viewModel.submit
                    : null,
                child: const Text('Buat report'),
              ),
              OutlinedButton(
                key: const ValueKey('report-generation-refresh'),
                onPressed: state.job != null && !state.job!.isTerminal
                    ? viewModel.refreshStatus
                    : null,
                child: const Text('Perbarui status'),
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
}
