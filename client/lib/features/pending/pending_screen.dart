// Purpose: render deferred papers and explicit report-generation job states.
// Boundary: the screen triggers only the injected local/fake repository contract.

import 'package:flutter/material.dart';

import '../../core/navigation/app_routes.dart';
import '../today/today_models.dart';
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
            tooltip: 'Perbarui daftar',
            onPressed: viewModel.refresh,
            icon: const Icon(Icons.refresh),
          ),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: viewModel.refresh,
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.all(16),
          children: <Widget>[
            // Tab Selector
            SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              physics: const ClampingScrollPhysics(),
              child: SegmentedButton<PendingTab>(
                segments: <ButtonSegment<PendingTab>>[
                  ButtonSegment<PendingTab>(
                    value: PendingTab.deferred,
                    label: Text('Tertunda (${state.deferredPapers.length})'),
                    icon: const Icon(Icons.pause_circle_outline, size: 16),
                  ),
                  ButtonSegment<PendingTab>(
                    value: PendingTab.processing,
                    label: Text('Sedang Diproses (${state.processingPapers.length})'),
                    icon: const Icon(Icons.sync, size: 16),
                  ),
                  ButtonSegment<PendingTab>(
                    value: PendingTab.completed,
                    label: Text('Selesai (${state.completedPapers.length})'),
                    icon: const Icon(Icons.check_circle_outline, size: 16),
                  ),
                ],
                selected: <PendingTab>{state.currentTab},
                onSelectionChanged: (selected) {
                  if (selected.isNotEmpty) {
                    viewModel.setTab(selected.first);
                  }
                },
              ),
            ),
            const SizedBox(height: 12),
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
          child: Text('Memuat daftar paper...'),
        ),
      );
    }
    if (state.papers.isEmpty) {
      return Card(
        key: const ValueKey('pending-empty'),
        child: Padding(
          padding: const EdgeInsets.all(20),
          child: Text(_emptyMessage(state.currentTab)),
        ),
      );
    }
    return Column(
      children: state.papers
          .map((pending) => _buildPaperCard(context, state, pending))
          .toList(growable: false),
    );
  }

  String _emptyMessage(PendingTab tab) {
    return switch (tab) {
      PendingTab.deferred =>
        'Belum ada paper tertunda. Kembali ke Today untuk meninjau paper.',
      PendingTab.processing =>
        'Tidak ada paper yang sedang diproses oleh worker saat ini.',
      PendingTab.completed =>
        'Belum ada laporan paper yang selesai dibuat.',
    };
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
          '${paper.title}, ${paper.authors}, status ${_tabTitle(state.currentTab)}',
      child: Card(
        key: ValueKey('pending-card-${paper.id}'),
        margin: const EdgeInsets.only(bottom: 12),
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text(
                paper.title,
                style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 15),
              ),
              const SizedBox(height: 4),
              Text(
                'Penulis: ${paper.authors}',
                style: TextStyle(color: Colors.grey.shade700, fontSize: 13),
              ),
              const SizedBox(height: 2),
              Text(
                'Waktu: ${_formatTimestamp(pending.deferredAtUtc)}',
                style: TextStyle(color: Colors.grey.shade600, fontSize: 12),
              ),
              const SizedBox(height: 10),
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
      final isScheduled = pending.nextAttemptAt != null &&
          pending.nextAttemptAt!.isAfter(DateTime.now());
      return Row(
        children: [
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
            decoration: BoxDecoration(
              color: isScheduled ? Colors.amber.shade50 : Colors.blue.shade50,
              borderRadius: BorderRadius.circular(6),
              border: Border.all(
                color: isScheduled ? Colors.amber.shade200 : Colors.blue.shade200,
              ),
            ),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                if (isScheduled) ...[
                  Icon(Icons.schedule, size: 14, color: Colors.amber.shade800),
                  const SizedBox(width: 6),
                  Text(
                    'Antrean (${_formatTimeOnly(pending.nextAttemptAt!)})',
                    style: TextStyle(
                      fontSize: 12,
                      color: Colors.amber.shade900,
                      fontWeight: FontWeight.bold,
                    ),
                  ),
                ] else ...[
                  const SizedBox(
                    width: 12,
                    height: 12,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  ),
                  const SizedBox(width: 6),
                  Text(
                    'Sedang Dianalisis',
                    style: TextStyle(
                      fontSize: 12,
                      color: Colors.blue.shade800,
                      fontWeight: FontWeight.bold,
                    ),
                  ),
                ],
              ],
            ),
          ),
          const Spacer(),
          FilledButton.tonal(
            onPressed: () {
              if (widget.onReportGenerationRequested != null && pending.jobId != null) {
                widget.onReportGenerationRequested!(paper.id, pending.jobId!);
              } else {
                Navigator.of(context).pushNamed(
                  AppRoutes.reportGenerate(paper.id),
                  arguments: pending.jobId,
                );
              }
            },
            child: const Text('Lihat Progress'),
          ),
        ],
      );
    }

    if (state.currentTab == PendingTab.completed) {
      return Row(
        children: [
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
            decoration: BoxDecoration(
              color: Colors.green.shade50,
              borderRadius: BorderRadius.circular(6),
              border: Border.all(color: Colors.green.shade200),
            ),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Icon(Icons.check_circle, size: 14, color: Colors.green.shade700),
                const SizedBox(width: 6),
                Text(
                  'Laporan Siap',
                  style: TextStyle(fontSize: 12, color: Colors.green.shade800, fontWeight: FontWeight.bold),
                ),
              ],
            ),
          ),
          const Spacer(),
          FilledButton(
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
            child: const Text('Buka Laporan'),
          ),
        ],
      );
    }

    // Default: Pending / Deferred
    return Wrap(
      spacing: 8,
      children: <Widget>[
        OutlinedButton(
          key: ValueKey('pending-open-${paper.id}'),
          onPressed: () => Navigator.of(context).pushNamed(AppRoutes.triage(paper.id)),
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
    );
  }

  String _tabTitle(PendingTab tab) {
    return switch (tab) {
      PendingTab.deferred => 'tertunda',
      PendingTab.processing => 'sedang diproses',
      PendingTab.completed => 'selesai',
    };
  }

  String _formatTimeOnly(DateTime time) {
    final local = time.toLocal();
    final h = local.hour.toString().padLeft(2, '0');
    final min = local.minute.toString().padLeft(2, '0');
    return '$h:$min';
  }

  String _formatTimestamp(DateTime time) {
    final local = time.toLocal();
    const months = ['Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun', 'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des'];
    final mStr = (local.month >= 1 && local.month <= 12) ? months[local.month - 1] : local.month.toString();
    final h = local.hour.toString().padLeft(2, '0');
    final min = local.minute.toString().padLeft(2, '0');
    return '${local.day} $mStr ${local.year}, $h:$min WIB';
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
        return 'Memuat daftar paper...';
      case PendingSyncState.ready:
        return switch (state.currentTab) {
          PendingTab.deferred =>
            '${state.deferredPapers.length} paper menunggu pembuatan laporan.',
          PendingTab.processing =>
            '${state.processingPapers.length} paper sedang diproses oleh worker.',
          PendingTab.completed =>
            '${state.completedPapers.length} laporan paper telah selesai dibuat.',
        };
      case PendingSyncState.offline:
        return 'Mode offline - data lokal ditampilkan.';
      case PendingSyncState.failure:
        return 'Daftar paper belum dapat dimuat: ${state.message}';
      case PendingSyncState.empty:
        return switch (state.currentTab) {
          PendingTab.deferred => 'Tidak ada paper pending',
          PendingTab.processing => 'Tidak ada paper yang sedang diproses',
          PendingTab.completed => 'Tidak ada laporan paper yang selesai',
        };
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
