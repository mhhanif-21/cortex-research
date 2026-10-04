// Purpose: render the cache-first Today daily paper workflow.
// Scope: list/progress/sync/navigation baseline; triage mutations belong to T04.

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:google_fonts/google_fonts.dart';

import '../../core/navigation/app_routes.dart';
import '../../core/theme/app_theme.dart';
import '../../core/widgets/primary_navigation_shell.dart';
import '../../core/widgets/status_view.dart';
import 'today_models.dart';
import 'today_view_model.dart';
part 'today_screen_header.dart';
part 'today_screen_paper_card.dart';

class TodayScreen extends StatefulWidget {
  const TodayScreen({
    super.key,
    required this.viewModel,
    this.onExploreRequested,
    this.onNotificationsRequested,
  });

  final TodayViewModel viewModel;
  final VoidCallback? onExploreRequested;
  final VoidCallback? onNotificationsRequested;

  @override
  State<TodayScreen> createState() => _TodayScreenState();
}

class _TodayScreenState extends State<TodayScreen> {
  TodayViewModel get viewModel => widget.viewModel;

  /// Tracks which paper IDs have been triaged so we can animate them out.
  final Set<String> _triaged = {};
  bool _initializedArgs = false;

  @override
  void initState() {
    super.initState();
    viewModel.addListener(_onStateChanged);
    viewModel.load();
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_initializedArgs) {
      _initializedArgs = true;
      final args = ModalRoute.of(context)?.settings.arguments;
      if (args is String && args.isNotEmpty) {
        viewModel.refresh(targetDate: args);
      }
    }
  }

  @override
  void dispose() {
    viewModel.removeListener(_onStateChanged);
    super.dispose();
  }

  void _onStateChanged() => setState(() {});

  void _onTriageAction(DailyPaper paper) {
    HapticFeedback.lightImpact();
    setState(() => _triaged.add(paper.id));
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

  Color _syncColor(SyncState state) {
    return switch (state) {
      SyncState.synced => AppColors.sage,
      SyncState.failure || SyncState.conflict => AppColors.terracotta,
      SyncState.offline || SyncState.stale => AppColors.copper,
      _ => AppColors.inkSoft,
    };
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

  @override
  Widget build(BuildContext context) {
    final state = viewModel.state;
    final total = state.papers.length;
    final triaged = state.triagedCount;
    final progress = total > 0 ? triaged / total : 0.0;
    final progressSubtitle = total > 0 ? '$triaged/$total triaged' : '0/0 triaged';

    final topBar = PrimaryTopBar(
      title: _WordmarkTitle(subtitle: progressSubtitle),
      onExploreRequested: widget.onExploreRequested,
      onNotificationsRequested: widget.onNotificationsRequested ?? () {},
      bottom: _CopperProgressBar(value: progress),
    );

    return Scaffold(
      backgroundColor: AppColors.background,
      appBar: topBar,
      body: RefreshIndicator(
        color: AppColors.copper,
        backgroundColor: AppColors.surface,
        onRefresh: viewModel.refresh,
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 20),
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
    final total = state.papers.length;
    final triaged = state.triagedCount;
    final progressText = 'Progres triase: $triaged dari $total paper selesai ditriase';

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Semantics(
          liveRegion: true,
          label: '${_syncLabel(state.syncState)}. $progressText',
          child: Container(
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
            decoration: BoxDecoration(
              color: AppColors.surface,
              borderRadius: BorderRadius.circular(12),
              border: Border.all(color: AppColors.border, width: 1),
            ),
            child: Row(
              children: <Widget>[
                Icon(
                  _syncIcon(state.syncState),
                  size: 18,
                  color: _syncColor(state.syncState),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        _syncLabel(state.syncState),
                        style: GoogleFonts.ibmPlexMono(
                          fontSize: 11,
                          fontWeight: FontWeight.w600,
                          color: _syncColor(state.syncState),
                        ),
                      ),
                      const SizedBox(height: 2),
                      Text(
                        progressText,
                        style: GoogleFonts.ibmPlexSans(
                          fontSize: 12,
                          color: AppColors.inkSoft,
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
        if (state.message.isNotEmpty) ...[
          const SizedBox(height: 8),
          Text(
            state.message,
            key: const ValueKey('today-sync-message'),
            style: GoogleFonts.ibmPlexSans(
              fontSize: 11.5,
              color: AppColors.inkFaint,
            ),
          ),
        ],
      ],
    );
  }

  Widget _buildContent(TodayViewState state) {
    if (state.syncState == SyncState.loading && state.papers.isEmpty) {
      return const StatusView(
        label: 'Memuat daftar paper',
        message: 'Mohon tunggu.',
        icon: Icons.hourglass_top,
      );
    }
    if (state.papers.isEmpty) {
      final isFailure = state.syncState == SyncState.failure;
      return Column(
        children: [
          StatusView(
            label: isFailure ? 'Daftar belum tersedia' : 'Daftar kosong',
            message: state.message.isNotEmpty
                ? state.message
                : 'Belum ada paper untuk hari ini.',
            icon: isFailure ? Icons.error_outline : Icons.inbox_outlined,
          ),
          const SizedBox(height: 16),
          FilledButton.icon(
            onPressed: () => Navigator.of(context).pushNamed(AppRoutes.pending),
            icon: const Icon(Icons.schedule),
            label: const Text('Buka Paper Tertunda'),
            style: FilledButton.styleFrom(backgroundColor: AppColors.copper),
          ),
          const SizedBox(height: 8),
          OutlinedButton.icon(
            onPressed: () => Navigator.of(context).pushNamed(AppRoutes.explore),
            icon: const Icon(Icons.explore_outlined),
            label: const Text('Jelajahi Paper'),
          ),
        ],
      );
    }
    return Column(
      children: state.papers.map((p) => _PaperCard(
        key: ValueKey('paper-card-${p.id}'),
        paper: p,
        isTriaged: _triaged.contains(p.id),
        onTap: () => Navigator.of(context).pushNamed(AppRoutes.triage(p.id)),
        onReject: () => _onTriageAction(p),
        onDefer: () => _onTriageAction(p),
        onAccept: () => _onTriageAction(p),
        statusLabel: viewModel.statusLabel(p.status),
      )).toList(growable: false),
    );
  }
}
