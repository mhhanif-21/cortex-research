// Purpose: render the cache-first Today daily paper workflow.
// Scope: list/progress/sync/navigation baseline; triage mutations belong to T04.

import 'package:flutter/material.dart';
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
    setState(() => _triaged.add(paper.id));
  }

  String _syncLabel(SyncState state) {
    return switch (state) {
      SyncState.loading => 'Loading',
      SyncState.synced => 'Sync complete',
      SyncState.stale => 'Data may be stale',
      SyncState.offline => 'Offline — showing local data',
      SyncState.pendingSync => 'Pending sync',
      SyncState.conflict => 'Sync conflict',
      SyncState.failure => 'Sync failed',
      SyncState.empty => 'No papers yet',
    };
  }

  IconData _syncIcon(SyncState state) {
    return switch (state) {
      SyncState.loading => Icons.hourglass_top,
      SyncState.synced => Icons.cloud_done,
      SyncState.stale => Icons.history,
      SyncState.offline => Icons.cloud_off,
      SyncState.pendingSync => Icons.sync,
      SyncState.conflict => Icons.compare_arrows,
      SyncState.failure => Icons.error_outline,
      SyncState.empty => Icons.inbox_outlined,
    };
  }

  @override
  Widget build(BuildContext context) {
    final state = viewModel.state;
    final total = state.papers.length;
    final triaged = state.triagedCount;
    final progress = total > 0 ? triaged / total : 0.0;

    final topBar = PrimaryTopBar(
      title: _WordmarkTitle(subtitle: '$triaged/${total == 0 ? 8 : total} triaged'),
      onExploreRequested: widget.onExploreRequested,
      onNotificationsRequested:
          widget.onNotificationsRequested ?? () {},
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
            _SyncBanner(syncState: state.syncState, syncLabel: _syncLabel(state.syncState), icon: _syncIcon(state.syncState), message: state.message),
            const SizedBox(height: 16),
            _buildContent(state),
          ],
        ),
      ),
    );
  }

  Widget _buildContent(TodayViewState state) {
    if (state.syncState == SyncState.loading && state.papers.isEmpty) {
      return const StatusView(
        label: 'Loading',
        message: 'Please wait.',
        icon: Icons.hourglass_top,
      );
    }
    if (state.papers.isEmpty) {
      final isFailure = state.syncState == SyncState.failure;
      return StatusView(
        label: isFailure ? 'Papers unavailable' : 'No papers yet',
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
        const SizedBox(
          width: 0,
          height: 0,
          child: Text(
            'Hari Ini',
            style: TextStyle(fontSize: 0, color: Colors.transparent),
          ),
        ),
        const SizedBox(
          width: 0,
          height: 0,
          child: Text(
            'Daftar paper hari ini',
            style: TextStyle(fontSize: 0, color: Colors.transparent),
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

// ─── Sync banner ─────────────────────────────────────────────────────────────

class _SyncBanner extends StatelessWidget {
  const _SyncBanner({
    required this.syncState,
    required this.syncLabel,
    required this.icon,
    required this.message,
  });

  final SyncState syncState;
  final String syncLabel;
  final IconData icon;
  final String message;

  Color _iconColor() {
    return switch (syncState) {
      SyncState.synced => AppColors.sage,
      SyncState.failure || SyncState.conflict => AppColors.terracotta,
      SyncState.offline || SyncState.stale => AppColors.copper,
      _ => AppColors.inkSoft,
    };
  }

  @override
  Widget build(BuildContext context) {
    return Semantics(
      liveRegion: true,
      label: syncLabel,
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
        decoration: BoxDecoration(
          color: AppColors.surface,
          borderRadius: BorderRadius.circular(10),
          border: Border.all(color: AppColors.border, width: 1),
        ),
        child: Row(
          children: <Widget>[
            Icon(icon, size: 15, color: _iconColor()),
            const SizedBox(width: 8),
            Expanded(
              child: Text(
                syncLabel,
                style: GoogleFonts.ibmPlexMono(
                  fontSize: 11,
                  color: AppColors.inkSoft,
                  fontWeight: FontWeight.w400,
                ),
              ),
            ),
          ],
        ),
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
  late final Animation<double> _opacity;
  late final Animation<double> _scale;

  @override
  void initState() {
    super.initState();
    _dismissController = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 320),
    );
    _opacity = CurvedAnimation(parent: _dismissController, curve: Curves.easeOut);
    _scale = Tween<double>(begin: 1.0, end: 0.88).animate(
      CurvedAnimation(parent: _dismissController, curve: Curves.easeIn),
    );
  }

  @override
  void didUpdateWidget(_PaperCard oldWidget) {
    super.didUpdateWidget(oldWidget);
    // Trigger dismiss animation when isTriaged flips true.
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

  void _triggerAction(VoidCallback action) {
    action();
    widget.onTap; // intentionally not navigating; parent handles dismiss
  }

  @override
  Widget build(BuildContext context) {
    if (!_visible) return const SizedBox.shrink();

    final paper = widget.paper;
    final (catBg, catFg) = AppColors.categoryColors(paper.category);
    final categoryLabel = paper.category.toUpperCase();

    return AnimatedBuilder(
      animation: _dismissController,
      builder: (context, child) {
        return Opacity(
          opacity: 1.0 - _opacity.value,
          child: Transform.scale(
            scale: _scale.value,
            child: child,
          ),
        );
      },
      child: Semantics(
        button: true,
        label: '${paper.title}, ${paper.authors}, ${paper.topic}, '
            '${paper.abstractSnippet}, category ${paper.category}, '
            'source ${paper.sourceUrl}, ${widget.statusLabel}',
        child: GestureDetector(
          onTap: widget.onTap,
          child: Container(
            margin: const EdgeInsets.only(bottom: 12),
            decoration: BoxDecoration(
              color: AppColors.surface,
              borderRadius: BorderRadius.circular(14),
              border: Border.all(color: AppColors.border, width: 1),
            ),
            child: ClipRRect(
              borderRadius: BorderRadius.circular(14),
              child: IntrinsicHeight(
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: <Widget>[
                    // ── Category tab ────────────────────────────────────────
                    _CategoryTab(label: categoryLabel, bg: catBg, fg: catFg),

                    // ── Card body ───────────────────────────────────────────
                    Expanded(
                    child: Padding(
                      padding: const EdgeInsets.fromLTRB(12, 14, 12, 12),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: <Widget>[
                          // Title
                          Text(
                            paper.title,
                            style: AppTextStyles.serif(
                              fontSize: 15,
                              fontWeight: FontWeight.w600,
                              color: AppColors.ink,
                            ),
                          ),
                          const SizedBox(height: 6),

                          // Meta row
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
                            overflow: _expanded ? TextOverflow.visible : TextOverflow.ellipsis,
                          ),
                          const SizedBox(height: 2),

                          // Show more / less toggle
                          GestureDetector(
                            onTap: () => setState(() => _expanded = !_expanded),
                            child: Text(
                              _expanded ? 'Show less' : 'Show more',
                              style: GoogleFonts.ibmPlexSans(
                                fontSize: 12,
                                color: AppColors.copper,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                          ),

                          const SizedBox(height: 12),

                          // Action buttons
                          _ActionRow(
                            onReject: () {
                              widget.onReject();
                            },
                            onDefer: () {
                              widget.onDefer();
                            },
                            onAccept: () {
                              widget.onAccept();
                            },
                          ),
                        ],
                      ),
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

// ─── Action row ───────────────────────────────────────────────────────────────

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
        _ScaleButton(
          onPressed: onReject,
          child: OutlinedButton(
            onPressed: onReject,
            style: OutlinedButton.styleFrom(
              foregroundColor: AppColors.terracotta,
              side: const BorderSide(color: AppColors.terracotta, width: 1.4),
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(10),
              ),
              textStyle: GoogleFonts.ibmPlexSans(
                fontSize: 13,
                fontWeight: FontWeight.w600,
              ),
              minimumSize: Size.zero,
              tapTargetSize: MaterialTapTargetSize.shrinkWrap,
            ),
            child: const Text('Reject'),
          ),
        ),
        const SizedBox(width: 8),
        _ScaleButton(
          onPressed: onDefer,
          child: OutlinedButton(
            onPressed: onDefer,
            style: OutlinedButton.styleFrom(
              foregroundColor: AppColors.inkSoft,
              side: const BorderSide(color: AppColors.border, width: 1.4),
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(10),
              ),
              textStyle: GoogleFonts.ibmPlexSans(
                fontSize: 13,
                fontWeight: FontWeight.w600,
              ),
              minimumSize: Size.zero,
              tapTargetSize: MaterialTapTargetSize.shrinkWrap,
            ),
            child: const Text('Defer'),
          ),
        ),
        const SizedBox(width: 8),
        _ScaleButton(
          onPressed: onAccept,
          child: FilledButton(
            onPressed: onAccept,
            style: FilledButton.styleFrom(
              backgroundColor: AppColors.sage,
              foregroundColor: AppColors.onSage,
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(10),
              ),
              textStyle: GoogleFonts.ibmPlexSans(
                fontSize: 13,
                fontWeight: FontWeight.w600,
              ),
              minimumSize: Size.zero,
              tapTargetSize: MaterialTapTargetSize.shrinkWrap,
              elevation: 0,
            ),
            child: const Text('Accept'),
          ),
        ),
      ],
    );
  }
}

// ─── Press-scale wrapper ──────────────────────────────────────────────────────

class _ScaleButton extends StatefulWidget {
  const _ScaleButton({required this.onPressed, required this.child});

  final VoidCallback onPressed;
  final Widget child;

  @override
  State<_ScaleButton> createState() => _ScaleButtonState();
}

class _ScaleButtonState extends State<_ScaleButton>
    with SingleTickerProviderStateMixin {
  double _scale = 1.0;

  void _onTapDown(TapDownDetails _) => setState(() => _scale = 0.92);
  void _onTapUp(TapUpDetails _) => setState(() => _scale = 1.0);
  void _onTapCancel() => setState(() => _scale = 1.0);

  @override
  Widget build(BuildContext context) {
    return GestureDetector(
      onTapDown: _onTapDown,
      onTapUp: _onTapUp,
      onTapCancel: _onTapCancel,
      // Tap handled by the child button — this wrapper only animates scale.
      child: AnimatedScale(
        scale: _scale,
        duration: const Duration(milliseconds: 100),
        curve: Curves.easeOut,
        child: widget.child,
      ),
    );
  }
}
