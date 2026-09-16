// Purpose: render the cache-first Today daily paper workflow.
// Scope: list/progress/sync/navigation baseline; triage mutations belong to T04.

import 'package:flutter/material.dart';

import '../../core/navigation/app_routes.dart';
import '../../core/widgets/status_view.dart';
import 'today_models.dart';
import 'today_view_model.dart';

class TodayScreen extends StatefulWidget {
  const TodayScreen({super.key, required this.viewModel});

  final TodayViewModel viewModel;

  @override
  State<TodayScreen> createState() => _TodayScreenState();
}

class _TodayScreenState extends State<TodayScreen> {
  TodayViewModel get viewModel => widget.viewModel;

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

  void _onStateChanged() => setState(() {});

  @override
  Widget build(BuildContext context) {
    final state = viewModel.state;
    return Scaffold(
      appBar: AppBar(
        title: const Text('Hari Ini'),
        actions: <Widget>[
          IconButton(
            key: const ValueKey('today-refresh'),
            tooltip: 'Perbarui daftar paper',
            onPressed: state.isRefreshing ? null : viewModel.refresh,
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
            _buildHeader(state),
            const SizedBox(height: 16),
            _buildContent(state),
          ],
        ),
      ),
    );
  }

  Widget _buildHeader(TodayViewState state) {
    final progress = '${state.triagedCount} dari ${state.papers.length} paper selesai ditriase';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        const Text('Daftar paper hari ini', style: TextStyle(fontSize: 24, fontWeight: FontWeight.bold)),
        const SizedBox(height: 4),
        const Text('Zona waktu: Asia/Jakarta'),
        const SizedBox(height: 12),
        Semantics(
          liveRegion: true,
          label: '${_syncLabel(state.syncState)}. $progress',
          child: Card(
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Row(
                children: <Widget>[
                  Icon(_syncIcon(state.syncState)),
                  const SizedBox(width: 8),
                  Expanded(child: Text('${_syncLabel(state.syncState)}\nProgres triase: $progress')),
                ],
              ),
            ),
          ),
        ),
        if (state.message.isNotEmpty) ...[
          const SizedBox(height: 8),
          Text(state.message, key: const ValueKey('today-sync-message')),
        ],
      ],
    );
  }

  Widget _buildContent(TodayViewState state) {
    if (state.syncState == SyncState.loading && state.papers.isEmpty) {
      return const StatusView(label: 'Memuat daftar paper', message: 'Mohon tunggu.', icon: Icons.hourglass_top);
    }
    if (state.papers.isEmpty) {
      final isFailure = state.syncState == SyncState.failure;
      return StatusView(
        label: isFailure ? 'Daftar belum tersedia' : 'Daftar kosong',
        message: state.message,
        icon: isFailure ? Icons.error_outline : Icons.inbox_outlined,
      );
    }
    return Column(
      children: state.papers.map(_paperCard).toList(growable: false),
    );
  }

  Widget _paperCard(DailyPaper paper) {
    final label = '${paper.title}, ${paper.authors}, ${paper.topic}, '
        '${paper.abstractSnippet}, kategori ${paper.category}, '
        'tautan sumber ${paper.sourceUrl}, ${viewModel.statusLabel(paper.status)}';
    return Semantics(
      key: ValueKey('paper-semantic-${paper.id}'),
      button: true,
      label: label,
      child: Card(
        margin: const EdgeInsets.only(bottom: 12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            ListTile(
              key: ValueKey('paper-${paper.id}'),
              isThreeLine: true,
              title: Text(paper.title),
              subtitle: Text('${paper.authors}\n${paper.topic}\n${paper.abstractSnippet}'),
              trailing: const Icon(Icons.chevron_right),
              onTap: () => Navigator.of(context).pushNamed(AppRoutes.triage(paper.id)),
            ),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16),
              child: Text('Kategori: ${paper.category}'),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(8, 0, 8, 8),
              child: Semantics(
                link: true,
                label: 'Tautan sumber paper: ${paper.sourceUrl}',
                child: TextButton(
                  key: ValueKey('source-link-${paper.id}'),
                  onPressed: () => _showSource(context, paper.sourceUrl),
                  child: Text('Sumber: ${paper.sourceUrl}'),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }

  Future<void> _showSource(BuildContext context, String sourceUrl) {
    return showDialog<void>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('Sumber paper'),
        content: SelectableText(sourceUrl),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(),
            child: const Text('Tutup'),
          ),
        ],
      ),
    );
  }

  String _syncLabel(SyncState state) {
    switch (state) {
      case SyncState.loading:
        return 'Memuat';
      case SyncState.synced:
        return 'Sinkronisasi selesai';
      case SyncState.stale:
        return 'Data lokal mungkin tertinggal';
      case SyncState.offline:
        return 'Luring - data lokal ditampilkan';
      case SyncState.pendingSync:
        return 'Menunggu sinkronisasi';
      case SyncState.conflict:
        return 'Perubahan bentrok';
      case SyncState.failure:
        return 'Sinkronisasi gagal';
      case SyncState.empty:
        return 'Belum ada paper';
    }
  }

  IconData _syncIcon(SyncState state) {
    switch (state) {
      case SyncState.loading:
        return Icons.hourglass_top;
      case SyncState.synced:
        return Icons.cloud_done;
      case SyncState.stale:
        return Icons.history;
      case SyncState.offline:
        return Icons.cloud_off;
      case SyncState.pendingSync:
        return Icons.sync;
      case SyncState.conflict:
        return Icons.compare_arrows;
      case SyncState.failure:
        return Icons.error_outline;
      case SyncState.empty:
        return Icons.inbox_outlined;
    }
  }
}
