// Bagian dari today_screen.dart: kartu paper dan aksi triase.
part of 'today_screen.dart';

// Paper card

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
                    // Card body tap area (Navigates to Triage)
                    InkWell(
                      key: ValueKey('paper-${paper.id}'),
                      onTap: widget.onTap,
                      child: IntrinsicHeight(
                        child: Row(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: <Widget>[
                            // Category vertical tab
                            _CategoryTab(label: categoryLabel, bg: catBg, fg: catFg),

                            // Card content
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

                    // Hairline Divider separating body from actions
                    const Divider(height: 1, thickness: 1, color: AppColors.borderSoft),

                    // Action Row (≥44dp target)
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

// Category vertical tab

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

// Action row (≥44dp targets)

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
