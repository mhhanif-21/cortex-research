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
    final (catBg, catFg) = AppColors.categoryColors(paper.category);

    return Container(
      decoration: BoxDecoration(
        color: AppColors.surface,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: AppColors.border),
      ),
      clipBehavior: Clip.antiAlias,
      child: IntrinsicHeight(
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            // Category vertical color strip
            Container(
              width: 5,
              color: catBg,
            ),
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
                        color: AppColors.ink,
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
                              color: AppColors.inkSoft,
                            ),
                          ),
                        ),
                        if (paper.category.isNotEmpty) ...[
                          const SizedBox(width: 8),
                          Container(
                            padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                            decoration: BoxDecoration(
                              color: catBg.withOpacity(0.2),
                              borderRadius: BorderRadius.circular(4),
                            ),
                            child: Text(
                              paper.category,
                              style: GoogleFonts.ibmPlexMono(
                                fontSize: 10,
                                fontWeight: FontWeight.w500,
                                color: catBg,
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
                        overflow: _expanded ? TextOverflow.visible : TextOverflow.ellipsis,
                        style: GoogleFonts.ibmPlexSans(
                          fontSize: 12.5,
                          color: AppColors.inkSoft,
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
                              color: AppColors.copper,
                            ),
                          ),
                        ),
                      ),
                    ],

                    const SizedBox(height: 10),
                    const Divider(color: AppColors.borderSoft, height: 1),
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

  Widget _buildStatusFooter(BuildContext context, DailyPaper paper) {
    switch (paper.status) {
      case PaperStatus.accepted:
      case PaperStatus.processing:
        return Row(
          children: [
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
              decoration: BoxDecoration(
                color: AppColors.sageTint,
                borderRadius: BorderRadius.circular(6),
                border: Border.all(color: AppColors.sage.withOpacity(0.6)),
              ),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  const Icon(Icons.check_circle_outline, size: 14, color: AppColors.sage),
                  const SizedBox(width: 5),
                  Text(
                    'Accepted',
                    style: GoogleFonts.ibmPlexMono(
                      fontSize: 11,
                      fontWeight: FontWeight.w600,
                      color: AppColors.sage,
                    ),
                  ),
                ],
              ),
            ),
            const Spacer(),
            if (paper.reportId != null)
              FilledButton(
                style: FilledButton.styleFrom(
                  backgroundColor: AppColors.copper,
                  foregroundColor: AppColors.onCopper,
                  padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
                  minimumSize: Size.zero,
                  tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                ),
                onPressed: () {
                  Navigator.of(context).pushNamed(AppRoutes.report(paper.reportId!));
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
        return Container(
          padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
          decoration: BoxDecoration(
            color: AppColors.terracottaTint,
            borderRadius: BorderRadius.circular(6),
            border: Border.all(color: AppColors.terracotta.withOpacity(0.6)),
          ),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Icon(Icons.close, size: 14, color: AppColors.terracotta),
              const SizedBox(width: 5),
              Text(
                'Rejected',
                style: GoogleFonts.ibmPlexMono(
                  fontSize: 11,
                  fontWeight: FontWeight.w600,
                  color: AppColors.terracotta,
                ),
              ),
            ],
          ),
        );

      case PaperStatus.deferred:
        return Row(
          children: [
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
              decoration: BoxDecoration(
                color: AppColors.steelTint,
                borderRadius: BorderRadius.circular(6),
                border: Border.all(color: AppColors.steel.withOpacity(0.6)),
              ),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  const Icon(Icons.schedule, size: 14, color: AppColors.steel),
                  const SizedBox(width: 5),
                  Text(
                    'Deferred to Pending',
                    style: GoogleFonts.ibmPlexMono(
                      fontSize: 11,
                      fontWeight: FontWeight.w600,
                      color: AppColors.steel,
                    ),
                  ),
                ],
              ),
            ),
            const Spacer(),
            OutlinedButton(
              style: OutlinedButton.styleFrom(
                foregroundColor: AppColors.steel,
                side: const BorderSide(color: AppColors.steel, width: 1),
                padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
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

      case PaperStatus.newPaper:
        // On a historical list, an un-triaged paper was not selected by the AI autonomous cycle
        return Container(
          padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
          decoration: BoxDecoration(
            color: AppColors.copperTint,
            borderRadius: BorderRadius.circular(6),
            border: Border.all(color: AppColors.copper.withOpacity(0.5)),
          ),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Icon(Icons.auto_awesome, size: 14, color: AppColors.copper),
              const SizedBox(width: 5),
              Text(
                'Skipped by AI (Not selected for report)',
                style: GoogleFonts.ibmPlexMono(
                  fontSize: 11,
                  fontWeight: FontWeight.w500,
                  color: AppColors.copper,
                ),
              ),
            ],
          ),
        );
    }
  }
}
