// Bagian dari daily_list_history_screen.dart: kartu makalah riwayat yang dapat diperluas.

part of 'daily_list_history_screen.dart';

class _HistoryPaperCard extends StatefulWidget {
  const _HistoryPaperCard({required this.paper});

  final DailyPaper paper;

  @override
  State<_HistoryPaperCard> createState() => _HistoryPaperCardState();
}

class _HistoryPaperCardState extends State<_HistoryPaperCard> {
  bool _expanded = false;

  @override
  Widget build(BuildContext context) {
    final paper = widget.paper;
    final theme = Theme.of(context);
    final tokens = context.appThemeTokens;
    final catBg = _categoryColors(tokens, paper.category).$1;
    final translationNotice = translationStatusNotice(paper.translationStatus);

    return Container(
      decoration: BoxDecoration(
        color: theme.colorScheme.surface,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: theme.colorScheme.outline),
      ),
      clipBehavior: Clip.antiAlias,
      child: IntrinsicHeight(
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            // Category vertical color strip
            Container(width: 5, color: catBg),
            Expanded(
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    // Title
                    Text(
                      paper.title,
                      style: GoogleFonts.sourceSerif4(
                        fontSize: 15,
                        fontWeight: FontWeight.w600,
                        color: theme.colorScheme.onSurface,
                        height: 1.3,
                      ),
                    ),
                    const SizedBox(height: 6),

                    // Meta: Authors + Category
                    Row(
                      children: [
                        Expanded(
                          child: Text(
                            paper.authors,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: GoogleFonts.ibmPlexMono(
                              fontSize: 11,
                              color: theme.colorScheme.onSurfaceVariant,
                            ),
                          ),
                        ),
                        if (paper.category.isNotEmpty) ...[
                          const SizedBox(width: 8),
                          Container(
                            padding: const EdgeInsets.symmetric(
                              horizontal: 6,
                              vertical: 2,
                            ),
                            decoration: BoxDecoration(
                              color: catBg.withValues(alpha: 0.2),
                              borderRadius: BorderRadius.circular(4),
                            ),
                            child: Text(
                              paper.category,
                              style: GoogleFonts.ibmPlexMono(
                                fontSize: 10,
                                fontWeight: FontWeight.w500,
                                color: theme.colorScheme.onSurface,
                              ),
                            ),
                          ),
                        ],
                      ],
                    ),
                    const SizedBox(height: 8),

                    // Abstract
                    if (paper.abstractSnippet.isNotEmpty) ...[
                      Text(
                        paper.abstractSnippet,
                        maxLines: _expanded ? 100 : 2,
                        overflow: _expanded
                            ? TextOverflow.visible
                            : TextOverflow.ellipsis,
                        style: GoogleFonts.ibmPlexSans(
                          fontSize: 12.5,
                          color: theme.colorScheme.onSurfaceVariant,
                          height: 1.4,
                        ),
                      ),
                      InkWell(
                        onTap: () => setState(() => _expanded = !_expanded),
                        child: Padding(
                          padding: const EdgeInsets.only(top: 4, bottom: 4),
                          child: Text(
                            _expanded ? 'Show less' : 'Show more',
                            style: GoogleFonts.ibmPlexMono(
                              fontSize: 11,
                              fontWeight: FontWeight.w500,
                              color: theme.colorScheme.primary,
                            ),
                          ),
                        ),
                      ),
                    ],

                    if (translationNotice != null) ...[
                      const SizedBox(height: 8),
                      _buildTranslationNotice(translationNotice),
                    ],

                    const SizedBox(height: 10),
                    Divider(color: theme.colorScheme.outlineVariant, height: 1),
                    const SizedBox(height: 10),

                    // Status Badge and contextual actions
                    _buildStatusFooter(context, paper),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }

  /// Indikator degradasi terjemahan; abstrak Inggris tetap ditampilkan.
  Widget _buildTranslationNotice(String notice) {
    final tokens = context.appThemeTokens;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 5),
      decoration: BoxDecoration(
        color: tokens.steelTint,
        borderRadius: BorderRadius.circular(6),
        border: Border.all(color: tokens.steel.withValues(alpha: 0.5)),
      ),
      child: Row(
        children: [
          Icon(Icons.translate, size: 13, color: tokens.steel),
          const SizedBox(width: 6),
          Expanded(
            child: Text(
              notice,
              style: GoogleFonts.ibmPlexMono(
                fontSize: 10.5,
                color: tokens.steel,
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildStatusFooter(BuildContext context, DailyPaper paper) {
    final theme = Theme.of(context);
    final tokens = context.appThemeTokens;
    switch (paper.status) {
      case PaperStatus.accepted:
      case PaperStatus.processing:
        return Row(
          children: [
            _statusBadge(
              status: paper.status,
              icon: paper.status == PaperStatus.processing
                  ? Icons.autorenew
                  : Icons.check_circle_outline,
              color: paper.status == PaperStatus.processing
                  ? tokens.copper
                  : tokens.sage,
              background: paper.status == PaperStatus.processing
                  ? tokens.copperTint
                  : tokens.sageTint,
            ),
            const Spacer(),
            if (paper.reportId != null)
              FilledButton(
                style: FilledButton.styleFrom(
                  backgroundColor: theme.colorScheme.primary,
                  foregroundColor: theme.colorScheme.onPrimary,
                  padding: const EdgeInsets.symmetric(
                    horizontal: 12,
                    vertical: 6,
                  ),
                  minimumSize: Size.zero,
                  tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                ),
                onPressed: () {
                  Navigator.of(
                    context,
                  ).pushNamed(AppRoutes.report(paper.reportId!));
                },
                child: Text(
                  'Open Report',
                  style: GoogleFonts.ibmPlexMono(
                    fontSize: 11,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
          ],
        );

      case PaperStatus.rejected:
      case PaperStatus.reportFailed:
        return _statusBadge(
          status: paper.status,
          icon: paper.status == PaperStatus.reportFailed
              ? Icons.error_outline
              : Icons.close,
          color: tokens.terracotta,
          background: tokens.terracottaTint,
        );

      case PaperStatus.deferred:
        return Row(
          children: [
            _statusBadge(
              status: paper.status,
              icon: Icons.schedule,
              color: tokens.steel,
              background: tokens.steelTint,
            ),
            const Spacer(),
            OutlinedButton(
              style: OutlinedButton.styleFrom(
                foregroundColor: tokens.steel,
                side: BorderSide(color: tokens.steel, width: 1),
                padding: const EdgeInsets.symmetric(
                  horizontal: 10,
                  vertical: 5,
                ),
                minimumSize: Size.zero,
                tapTargetSize: MaterialTapTargetSize.shrinkWrap,
              ),
              onPressed: () {
                Navigator.of(context).pushNamed(AppRoutes.pending);
              },
              child: Text(
                'View in Pending',
                style: GoogleFonts.ibmPlexMono(
                  fontSize: 11,
                  fontWeight: FontWeight.w500,
                ),
              ),
            ),
          ],
        );

      case PaperStatus.selectedByAi:
        return _statusBadge(
          status: paper.status,
          icon: Icons.auto_awesome,
          color: tokens.copper,
          background: tokens.copperTint,
        );

      case PaperStatus.newPaper:
        return _statusBadge(
          status: paper.status,
          icon: Icons.remove_circle_outline,
          color: tokens.steel,
          background: tokens.steelTint,
        );
    }
  }

  /// Lencana status tunggal dengan ikon dan warna sesuai status paper.
  Widget _statusBadge({
    required PaperStatus status,
    required IconData icon,
    required Color color,
    required Color background,
  }) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
      decoration: BoxDecoration(
        color: background,
        borderRadius: BorderRadius.circular(6),
        border: Border.all(color: color.withValues(alpha: 0.6)),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, size: 14, color: color),
          const SizedBox(width: 5),
          Text(
            paperStatusLabel(status),
            style: GoogleFonts.ibmPlexMono(
              fontSize: 11,
              fontWeight: FontWeight.w600,
              color: color,
            ),
          ),
        ],
      ),
    );
  }
}

/// Memilih pasangan warna kategori dari palet yang mengikuti tema aktif.
(Color, Color) _categoryColors(AppThemeTokens tokens, String category) {
  return switch (category.toLowerCase()) {
    'cs.ai' || 'ai' => (tokens.catAI, tokens.catAIText),
    'cs.lg' || 'machine-learning' => (tokens.catLG, tokens.catLGText),
    'cs.cl' || 'nlp' => (tokens.catCL, tokens.catCLText),
    'cs.cv' || 'computer-vision' => (tokens.catCV, tokens.catCVText),
    'cs.ir' || 'information-retrieval' => (tokens.catIR, tokens.catIRText),
    'stat.ml' || 'statistical-ml' => (tokens.catStatML, tokens.catStatMLText),
    _ => (tokens.surface2, tokens.inkSoft),
  };
}
