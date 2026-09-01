// Purpose: render deferred papers and explicit report-generation job states.
// Boundary: the screen triggers only the injected local/fake repository contract.

import 'package:flutter/material.dart';

import '../../core/navigation/app_routes.dart';
import 'pending_models.dart';
import 'pending_view_model.dart';

class PendingScreen extends StatefulWidget {
  const PendingScreen({
    super.key,
    required this.viewModel,
    this.onReportGenerationRequested,
  });

  final PendingViewModel viewModel;
  final void Function(String paperId, String jobId)?
  onReportGenerationRequested;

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

  @override
  Widget build(BuildContext context) {
    final state = viewModel.state;
    return Scaffold(
      appBar: AppBar(
        title: Text('Pending (${state.papers.length})'),
        actions: <Widget>[
          IconButton(
            key: const ValueKey('pending-refresh-button'),
            tooltip: 'Refresh pending',
            onPressed: viewModel.refresh,
            icon: const Icon(Icons.refresh),
          ),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: viewModel.refresh,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: <Widget>[
            Semantics(
              liveRegion: true,
              label: _statusLabel(state),
              child: Card(
                key: const ValueKey('pending-status'),
                child: Padding(
                  padding: const EdgeInsets.all(12),
                  child: Text(_statusLabel(state)),
                ),
              ),
            ),
            const SizedBox(height: 12),
            if (state.generationState != ReportGenerationState.idle)
              _buildJobBanner(state),
            _buildContent(context, state),
          ],
        ),
      ),
    );
  }

  Widget _buildContent(BuildContext context, PendingViewState state) {
    if (state.syncState == PendingSyncState.loading && state.papers.isEmpty) {
      return const Center(
        child: Padding(
          padding: EdgeInsets.all(32),
          child: Text('Memuat paper tertunda...'),
        ),
      );
    }
    if (state.papers.isEmpty) {
      return const Card(
        key: ValueKey('pending-empty'),
        child: Padding(
          padding: EdgeInsets.all(20),
          child: Text(
            'Belum ada paper tertunda. Kembali ke Today untuk meninjau paper.',
          ),
        ),
      );
    }
    return Column(
      children: state.papers
          .map((pending) => _buildPaperCard(context, state, pending))
          .toList(growable: false),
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
          '${paper.title}, ${paper.authors}, status ditunda, deferred ${pending.deferredAtUtc.toIso8601String()}',
      child: Card(
        key: ValueKey('pending-card-${paper.id}'),
        margin: const EdgeInsets.only(bottom: 12),
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text(
                paper.title,
                style: const TextStyle(fontWeight: FontWeight.bold),
              ),
              const SizedBox(height: 4),
              Text('Penulis: ${paper.authors}'),
              Text('Ditunda: ${pending.deferredAtUtc.toIso8601String()}'),
              const SizedBox(height: 8),
              Wrap(
                spacing: 8,
                children: <Widget>[
                  OutlinedButton(
                    key: ValueKey('pending-open-${paper.id}'),
                    onPressed: () => Navigator.of(
                      context,
                    ).pushNamed(AppRoutes.triage(paper.id)),
                    child: const Text('Buka paper'),
                  ),
                  FilledButton(
                    key: ValueKey('pending-generate-${paper.id}'),
                    onPressed: isProcessing
                        ? null
                        : () => viewModel.generateReport(paper.id),
                    child: Text(
                      isProcessing
                          ? 'Memproses...'
                          : (isRetry ? 'Coba lagi' : 'Generate report'),
                    ),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildJobBanner(PendingViewState state) {
    final canOpenJob = state.activePaperId != null && state.jobId != null;
    return Semantics(
      liveRegion: true,
      label: _jobLabel(state),
      child: Card(
        key: const ValueKey('pending-job-banner'),
        child: ListTile(
          leading: Icon(_jobIcon(state.generationState)),
          title: Text(_jobTitle(state.generationState)),
          subtitle: Text(state.message),
          trailing: canOpenJob && widget.onReportGenerationRequested != null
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

  String _statusLabel(PendingViewState state) {
    switch (state.syncState) {
      case PendingSyncState.loading:
        return 'Memuat daftar pending';
      case PendingSyncState.ready:
        return '${state.papers.length} paper menunggu generasi report';
      case PendingSyncState.offline:
        return 'Offline - pending lokal ditampilkan';
      case PendingSyncState.failure:
        return 'Daftar pending gagal dimuat: ${state.message}';
      case PendingSyncState.empty:
        return 'Tidak ada paper pending';
    }
  }

  String _jobLabel(PendingViewState state) =>
      '${_jobTitle(state.generationState)}: ${state.message}';

  String _jobTitle(ReportGenerationState state) {
    switch (state) {
      case ReportGenerationState.idle:
        return 'Belum ada job';
      case ReportGenerationState.processing:
        return 'Generasi report diproses';
      case ReportGenerationState.ready:
        return 'Generasi report selesai';
      case ReportGenerationState.quota:
        return 'Kuota generasi belum tersedia';
      case ReportGenerationState.failed:
        return 'Generasi report gagal';
    }
  }

  IconData _jobIcon(ReportGenerationState state) {
    switch (state) {
      case ReportGenerationState.processing:
        return Icons.hourglass_top;
      case ReportGenerationState.ready:
        return Icons.check_circle;
      case ReportGenerationState.quota:
        return Icons.schedule;
      case ReportGenerationState.failed:
        return Icons.error_outline;
      case ReportGenerationState.idle:
        return Icons.info_outline;
    }
  }
}
