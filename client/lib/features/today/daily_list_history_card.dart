// Bagian dari daily_list_history_screen.dart: kartu makalah riwayat yang dapat diperluas.
// Kartu memakai komponen bersama core/ui dan token tema aktif tanpa warna mentah.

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
    final tokens = context.appThemeTokens;
    final paper = widget.paper;
    final translationNotice = translationStatusNotice(paper.translationStatus);
    return Container(
      decoration: BoxDecoration(
        color: tokens.surface,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: tokens.border),
      ),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text(
              paper.title,
              style: TextStyle(
                fontSize: 15,
                fontWeight: FontWeight.w600,
                height: 1.3,
                color: tokens.ink,
              ),
            ),
            const SizedBox(height: 6),
            Row(
              children: <Widget>[
                Expanded(
                  child: Text(
                    paper.authors,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontSize: 12, color: tokens.inkSoft),
                  ),
                ),
                if (paper.category.isNotEmpty) ...<Widget>[
                  const SizedBox(width: 8),
                  AppChip(
                    label: paper.category,
                    dotColor: _categoryDotColor(tokens, paper.category),
                  ),
                ],
              ],
            ),
            if (paper.abstractSnippet.isNotEmpty) ...<Widget>[
              const SizedBox(height: 8),
              Text(
                paper.abstractSnippet,
                maxLines: _expanded ? 100 : 2,
                overflow: _expanded
                    ? TextOverflow.visible
                    : TextOverflow.ellipsis,
                style: TextStyle(fontSize: 13, height: 1.4, color: tokens.ink2),
              ),
              AppTextLink(
                label: _expanded ? 'Show less' : 'Show more',
                onPressed: () => setState(() => _expanded = !_expanded),
              ),
            ],
            if (translationNotice != null) ...<Widget>[
              const SizedBox(height: 8),
              AppStatusBanner(message: translationNotice),
            ],
            const SizedBox(height: 10),
            _buildStatusFooter(context, paper),
          ],
        ),
      ),
    );
  }

  /// Footer status paper dengan aksi kontekstual memakai komponen bersama.
  Widget _buildStatusFooter(BuildContext context, DailyPaper paper) {
    final tokens = context.appThemeTokens;
    switch (paper.status) {
      case PaperStatus.accepted:
      case PaperStatus.processing:
        return Row(
          children: <Widget>[
            _statusChip(tokens, paper.status),
            const Spacer(),
            if (paper.reportId != null)
              AppPrimaryButton(
                label: 'Open Report',
                icon: Icons.open_in_new,
                onPressed: () => Navigator.of(
                  context,
                ).pushNamed(AppRoutes.report(paper.reportId!)),
              ),
          ],
        );

      case PaperStatus.rejected:
      case PaperStatus.reportFailed:
      case PaperStatus.selectedByAi:
      case PaperStatus.newPaper:
        return Align(
          alignment: Alignment.centerLeft,
          child: _statusChip(tokens, paper.status),
        );

      case PaperStatus.deferred:
        return Row(
          children: <Widget>[
            _statusChip(tokens, paper.status),
            const Spacer(),
            AppPrimaryButton(
              label: 'View in Pending',
              tone: AppButtonTone.secondary,
              onPressed: () =>
                  Navigator.of(context).pushNamed(AppRoutes.pending),
            ),
          ],
        );
    }
  }

  /// Lencana status tunggal memakai chip bersama dengan titik warna status.
  Widget _statusChip(AppThemeTokens tokens, PaperStatus status) => AppChip(
    label: paperStatusLabel(status),
    dotColor: statusDotColor(tokens, status),
  );
}

/// Warna titik lencana status paper dari token tema aktif.
Color statusDotColor(AppThemeTokens tokens, PaperStatus status) =>
    switch (status) {
      PaperStatus.accepted => tokens.sage,
      PaperStatus.processing => tokens.copper,
      PaperStatus.deferred => tokens.steel,
      PaperStatus.rejected || PaperStatus.reportFailed => tokens.terracotta,
      PaperStatus.selectedByAi => tokens.copper,
      PaperStatus.newPaper => tokens.steel,
    };

/// Warna titik kategori paper dari palet tema aktif.
Color _categoryDotColor(AppThemeTokens tokens, String category) {
  return switch (category.toLowerCase()) {
    'cs.ai' || 'ai' => tokens.catAI,
    'cs.lg' || 'machine-learning' => tokens.catLG,
    'cs.cl' || 'nlp' => tokens.catCL,
    'cs.cv' || 'computer-vision' => tokens.catCV,
    'cs.ir' || 'information-retrieval' => tokens.catIR,
    'stat.ml' || 'statistical-ml' => tokens.catStatML,
    _ => tokens.inkSoft,
  };
}
