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
        if (state.message.isNotEmpty && state.syncState != SyncState.synced) ...[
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
      return StatusView(
        label: isFailure ? 'Daftar belum tersedia' : 'Daftar kosong',
        message: state.message,
        icon: isFailure ? Icons.error_outline : Icons.inbox_outlined,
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

// ─── Wordmark title widget ────────────────────────────────────────────────────

class _WordmarkTitle extends StatelessWidget {
  const _WordmarkTitle({required this.subtitle});

  final String subtitle;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: <Widget>[
        Text(
          'cortex',
          style: GoogleFonts.sourceSerif4(
            fontSize: 20,
            fontWeight: FontWeight.w600,
            fontStyle: FontStyle.italic,
            color: AppColors.copper,
            letterSpacing: 0.01,
            height: 1.1,
          ),
        ),
        const SizedBox(height: 1),
        Text(
          subtitle,
          style: GoogleFonts.ibmPlexMono(
            fontSize: 10.5,
            color: AppColors.inkSoft,
            fontWeight: FontWeight.w400,
            height: 1.2,
          ),
        ),
      ],
    );
  }
}

// ─── Copper progress bar (PreferredSizeWidget for AppBar.bottom) ──────────────

class _CopperProgressBar extends StatelessWidget implements PreferredSizeWidget {
  const _CopperProgressBar({required this.value});

  final double value;

  @override
  Size get preferredSize => const Size.fromHeight(3);

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      height: 3,
      child: LinearProgressIndicator(
        value: value,
        backgroundColor: AppColors.surface2,
        color: AppColors.copper,
        minHeight: 3,
      ),
    );
  }
}

// ─── Paper card ──────────────────────────────────────────────────────────────

class _PaperCard extends StatefulWidget {
  const _PaperCard({
    super.key,
    required this.paper,
    required this.isTriaged,
    required this.onTap,
    required this.onReject,
    required this.onDefer,
    required this.onAccept,
    required this.statusLabel,
  });

  final DailyPaper paper;
  final bool isTriaged;
  final VoidCallback onTap;
  final VoidCallback onReject;
  final VoidCallback onDefer;
  final VoidCallback onAccept;
  final String statusLabel;

  @override
  State<_PaperCard> createState() => _PaperCardState();
}

class _PaperCardState extends State<_PaperCard>
    with SingleTickerProviderStateMixin {
  bool _expanded = false;
  bool _visible = true;

  late final AnimationController _dismissController;
  late final Animation<double> _scale;

  @override
  void initState() {
    super.initState();
    _dismissController = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 320),
    );
    _scale = Tween<double>(begin: 1.0, end: 0.92).animate(
      CurvedAnimation(parent: _dismissController, curve: Curves.easeIn),
    );
  }

  @override
  void didUpdateWidget(_PaperCard oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.isTriaged && !oldWidget.isTriaged) {
      _dismissController.forward().then((_) {
        if (mounted) setState(() => _visible = false);
      });
    }
  }

  @override
  void dispose() {
    _dismissController.dispose();
    super.dispose();
  }

  Future<void> _showSource(BuildContext context, String sourceUrl) {
    return showDialog<void>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        backgroundColor: AppColors.surface,
        title: Text(
          'Paper Source',
          style: GoogleFonts.sourceSerif4(fontWeight: FontWeight.w600),
        ),
        content: SelectableText(
          sourceUrl,
          style: GoogleFonts.ibmPlexMono(color: AppColors.copper),
        ),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(),
            child: const Text('Close'),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    if (!_visible) return const SizedBox.shrink();

    final paper = widget.paper;
    final (catBg, catFg) = AppColors.categoryColors(paper.category);
    final categoryLabel = paper.category.toUpperCase();

    return SizeTransition(
      sizeFactor: Tween<double>(begin: 1.0, end: 0.0).animate(
        CurvedAnimation(
          parent: _dismissController,
          curve: const Interval(0.3, 1.0, curve: Curves.easeInOut),
        ),
      ),
      child: FadeTransition(
        opacity: Tween<double>(begin: 1.0, end: 0.0).animate(
          CurvedAnimation(
            parent: _dismissController,
            curve: const Interval(0.0, 0.6, curve: Curves.easeOut),
          ),
        ),
        child: ScaleTransition(
          scale: _scale,
          child: Semantics(
            key: ValueKey('paper-semantic-${paper.id}'),
            button: true,
            label: '${paper.title}, ${paper.authors}, ${paper.topic}, '
                '${paper.abstractSnippet}, kategori ${paper.category}, '
                'tautan sumber ${paper.sourceUrl}, ${widget.statusLabel}',
            child: Container(
              margin: const EdgeInsets.only(bottom: 14),
              child: Material(
                color: AppColors.surface,
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(14),
                  side: const BorderSide(color: AppColors.border, width: 1),
                ),
                clipBehavior: Clip.antiAlias,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    // ── Card body tap area (Navigates to Triage) ─────────
                    InkWell(
                      key: ValueKey('paper-${paper.id}'),
                      onTap: widget.onTap,
                      child: IntrinsicHeight(
                        child: Row(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: <Widget>[
                            // ── Category vertical tab ────────────────────────────
                            _CategoryTab(label: categoryLabel, bg: catBg, fg: catFg),

                            // ── Card content ─────────────────────────────────────
                            Expanded(
                              child: Padding(
                                padding: const EdgeInsets.fromLTRB(14, 14, 14, 12),
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: <Widget>[
                                    // Title
                                    Text(
                                      paper.title,
                                      style: AppTextStyles.serif(
                                        fontSize: 16,
                                        fontWeight: FontWeight.w600,
                                        color: AppColors.ink,
                                      ),
                                    ),
                                    const SizedBox(height: 6),

                                    // Meta row: authors · topic
                                    Text(
                                      '${paper.authors}  ·  ${paper.topic}',
                                      style: AppTextStyles.mono(
                                        fontSize: 11,
                                        color: AppColors.inkSoft,
                                      ),
                                      maxLines: 1,
                                      overflow: TextOverflow.ellipsis,
                                    ),
                                    const SizedBox(height: 8),

                                    // Abstract
                                    Text(
                                      paper.abstractSnippet,
                                      style: GoogleFonts.ibmPlexSans(
                                        fontSize: 13,
                                        color: AppColors.inkSoft,
                                        height: 1.5,
                                      ),
                                      maxLines: _expanded ? null : 2,
                                      overflow: _expanded
                                          ? TextOverflow.visible
                                          : TextOverflow.ellipsis,
                                    ),
                                    const SizedBox(height: 4),

                                    // Show more / less toggle
                                    GestureDetector(
                                      onTap: () =>
                                          setState(() => _expanded = !_expanded),
                                      child: Padding(
                                        padding: const EdgeInsets.symmetric(vertical: 2),
                                        child: Text(
                                          _expanded ? 'Show less' : 'Show more',
                                          style: GoogleFonts.ibmPlexSans(
                                            fontSize: 12,
                                            color: AppColors.copper,
                                            fontWeight: FontWeight.w600,
                                          ),
                                        ),
                                      ),
                                    ),
                                    const SizedBox(height: 8),

                                    // Category & Source metadata
                                    Text(
                                      'Kategori: ${paper.category}',
                                      style: GoogleFonts.ibmPlexSans(
                                        fontSize: 11.5,
                                        color: AppColors.inkSoft,
                                      ),
                                    ),
                                    const SizedBox(height: 4),
                                    Semantics(
                                      link: true,
                                      label: 'Tautan sumber paper: ${paper.sourceUrl}',
                                      child: InkWell(
                                        key: ValueKey('source-link-${paper.id}'),
                                        onTap: () => _showSource(context, paper.sourceUrl),
                                        child: Text(
                                          'Sumber: ${paper.sourceUrl}',
                                          style: GoogleFonts.ibmPlexMono(
                                            fontSize: 11,
                                            color: AppColors.copper,
                                            decoration: TextDecoration.underline,
                                          ),
                                          maxLines: 1,
                                          overflow: TextOverflow.ellipsis,
                                        ),
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),

                    // ── Hairline Divider separating body from actions ────
                    const Divider(height: 1, thickness: 1, color: AppColors.borderSoft),

                    // ── Action Row (≥44dp target) ─────────────────────────
                    Padding(
                      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
                      child: _ActionRow(
                        onReject: widget.onReject,
                        onDefer: widget.onDefer,
                        onAccept: widget.onAccept,
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

// ─── Category vertical tab ────────────────────────────────────────────────────

class _CategoryTab extends StatelessWidget {
  const _CategoryTab({
    required this.label,
    required this.bg,
    required this.fg,
  });

  final String label;
  final Color bg;
  final Color fg;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: 26,
      color: bg,
      alignment: Alignment.center,
      child: RotatedBox(
        quarterTurns: 3, // 270° — text reads bottom-to-top
        child: Text(
          label,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: GoogleFonts.ibmPlexMono(
            fontSize: 9,
            fontWeight: FontWeight.w600,
            color: fg,
            letterSpacing: 0.5,
          ),
        ),
      ),
    );
  }
}

// ─── Action row (≥44dp targets) ───────────────────────────────────────────────

class _ActionRow extends StatelessWidget {
  const _ActionRow({
    required this.onReject,
    required this.onDefer,
    required this.onAccept,
  });

  final VoidCallback onReject;
  final VoidCallback onDefer;
  final VoidCallback onAccept;

  @override
  Widget build(BuildContext context) {
    return Row(
      children: <Widget>[
        Expanded(
          child: SizedBox(
            height: 44,
            child: OutlinedButton(
              onPressed: onReject,
              style: OutlinedButton.styleFrom(
                foregroundColor: AppColors.terracotta,
                side: const BorderSide(color: AppColors.terracotta, width: 1.4),
                padding: const EdgeInsets.symmetric(horizontal: 8),
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(10),
                ),
                textStyle: GoogleFonts.ibmPlexSans(
                  fontSize: 13,
                  fontWeight: FontWeight.w600,
                ),
              ),
              child: const Text('Reject'),
            ),
          ),
        ),
        const SizedBox(width: 8),
        Expanded(
          child: SizedBox(
            height: 44,
            child: OutlinedButton(
              onPressed: onDefer,
              style: OutlinedButton.styleFrom(
                foregroundColor: AppColors.inkSoft,
                side: const BorderSide(color: AppColors.border, width: 1.4),
                padding: const EdgeInsets.symmetric(horizontal: 8),
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(10),
                ),
                textStyle: GoogleFonts.ibmPlexSans(
                  fontSize: 13,
                  fontWeight: FontWeight.w600,
                ),
              ),
              child: const Text('Defer'),
            ),
          ),
        ),
        const SizedBox(width: 8),
        Expanded(
          child: SizedBox(
            height: 44,
            child: FilledButton(
              onPressed: onAccept,
              style: FilledButton.styleFrom(
                backgroundColor: AppColors.sage,
                foregroundColor: AppColors.onSage,
                padding: const EdgeInsets.symmetric(horizontal: 8),
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(10),
                ),
                textStyle: GoogleFonts.ibmPlexSans(
                  fontSize: 13,
                  fontWeight: FontWeight.w600,
                ),
                elevation: 0,
              ),
              child: const Text('Accept'),
            ),
          ),
        ),
      ],
    );
  }
}
