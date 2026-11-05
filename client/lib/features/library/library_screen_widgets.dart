// Bagian komponen tampilan privat layar pustaka: kartu laporan, rating, dan menu.
part of 'library_screen.dart';

/// Kartu satu laporan dengan metadata kategori, format, rating, dan menu aksi.
class _LibraryReportCard extends StatelessWidget {
  const _LibraryReportCard({
    super.key,
    required this.report,
    required this.onOpen,
    required this.onRate,
    required this.onMenu,
  });

  final LibraryReport report;
  final VoidCallback onOpen;
  final ValueChanged<int?> onRate;
  final VoidCallback onMenu;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final (categoryColor, _) = _categoryColors(tokens, report.category);
    final dateLabel = formatDateYmd(report.publishedAtUtc);

    return Container(
      margin: const EdgeInsets.only(bottom: 16),
      decoration: BoxDecoration(
        color: tokens.surface,
        border: Border.all(color: tokens.border),
        borderRadius: BorderRadius.circular(24),
      ),
      child: Padding(
        padding: const EdgeInsets.all(20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Expanded(
                  child: InkWell(
                    key: ValueKey('library-open-${report.id}'),
                    onTap: onOpen,
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          report.title,
                          style: researchTitleStyle(
                            context,
                            size: 17,
                            height: 1.25,
                          ),
                        ),
                        if (report.authors.isNotEmpty)
                          Padding(
                            padding: const EdgeInsets.only(top: 8),
                            child: Text(
                              report.authors,
                              maxLines: 2,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(
                                fontSize: 12,
                                height: 1.5,
                                color: tokens.inkSoft,
                              ),
                            ),
                          ),
                      ],
                    ),
                  ),
                ),
                AppIconButton(
                  key: ValueKey('library-menu-${report.id}'),
                  icon: Icons.more_horiz,
                  tooltip: 'Report options',
                  onPressed: onMenu,
                ),
              ],
            ),
            const SizedBox(height: 12),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                if (report.category.isNotEmpty)
                  AppChip(
                    label: _humanizeCategory(report.category),
                    dotColor: categoryColor,
                  ),
                Text(
                  dateLabel,
                  style: TextStyle(
                    fontSize: 11,
                    fontFamily: 'JetBrainsMono',
                    color: tokens.inkSoft,
                  ),
                ),
              ],
            ),
            const Padding(
              padding: EdgeInsets.symmetric(vertical: 16),
              child: Divider(),
            ),
            _RatingControl(
              key: ValueKey('library-rate-${report.id}'),
              rating: report.rating,
              onTap: onRate,
            ),
          ],
        ),
      ),
    );
  }
}

/// Menampilkan skala sepuluh nilai; setiap pilihan membuka draft sebelum submit.
class _RatingControl extends StatelessWidget {
  const _RatingControl({super.key, required this.rating, required this.onTap});
  final int? rating;
  final ValueChanged<int?> onTap;

  /// Mempertahankan aksi generic dan memberikan nilai awal pada dialog rating.
  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return InkWell(
      onTap: () => onTap(null),
      borderRadius: BorderRadius.circular(12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            rating == null
                ? 'Your rating · Not rated'
                : 'Your rating · $rating/10',
            style: TextStyle(
              fontSize: 11,
              color: tokens.inkSoft,
              fontFamily: 'JetBrainsMono',
            ),
          ),
          const SizedBox(height: 8),
          Wrap(
            spacing: 4,
            runSpacing: 6,
            children: [
              for (var score = 1; score <= 10; score++)
                Semantics(
                  label: 'Rate $score out of 10',
                  button: true,
                  selected: score == rating,
                  child: InkWell(
                    onTap: () => onTap(score),
                    borderRadius: BorderRadius.circular(20),
                    child: Container(
                      width: 27,
                      height: 34,
                      alignment: Alignment.center,
                      decoration: BoxDecoration(
                        shape: BoxShape.circle,
                        color: score <= (rating ?? 0)
                            ? tokens.copper
                            : tokens.surface,
                        border: Border.all(
                          color: score <= (rating ?? 0)
                              ? tokens.copper
                              : tokens.borderStrong,
                        ),
                      ),
                      child: Text(
                        '$score',
                        style: TextStyle(
                          fontSize: 11,
                          color: score <= (rating ?? 0)
                              ? tokens.onCopper
                              : tokens.inkSoft,
                        ),
                      ),
                    ),
                  ),
                ),
            ],
          ),
        ],
      ),
    );
  }
}

/// Menu aksi laporan sesuai pola LibraryMenu.
class _LibraryMenuSheet extends StatelessWidget {
  const _LibraryMenuSheet({
    required this.report,
    required this.onRate,
    required this.onGenerate,
    required this.onDelete,
  });

  final LibraryReport report;
  final VoidCallback onRate;
  final VoidCallback onGenerate;
  final VoidCallback onDelete;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Text(
          report.title,
          style: Theme.of(
            context,
          ).textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w700),
        ),
        const SizedBox(height: 4),
        Text(
          _humanizeCategory(report.category),
          style: TextStyle(fontSize: 12, color: tokens.inkSoft),
        ),
        const SizedBox(height: 12),
        AppListRow(
          key: ValueKey('library-menu-rate-${report.id}'),
          title: 'Rate report',
          leading: Icon(
            Icons.star_outline_rounded,
            size: 22,
            color: tokens.inkSoft,
          ),
          trailing: report.rating == null
              ? null
              : Text(
                  '${report.rating} / 10',
                  style: TextStyle(fontSize: 13, color: tokens.inkSoft),
                ),
          onTap: onRate,
        ),
        AppListRow(
          key: ValueKey('library-generate-${report.id}'),
          title: 'Generate another format',
          leading: Icon(
            Icons.grid_view_outlined,
            size: 22,
            color: tokens.inkSoft,
          ),
          onTap: onGenerate,
        ),
        AppListRow(
          key: ValueKey('library-delete-${report.id}'),
          title: 'Delete report',
          leading: Icon(
            Icons.delete_outline_rounded,
            size: 22,
            color: tokens.terracottaText,
          ),
          onTap: onDelete,
        ),
      ],
    );
  }
}

/// Memetakan kategori ke pasangan warna token agar tidak memakai warna mentah.
(Color, Color) _categoryColors(AppThemeTokens tokens, String category) {
  return switch (category.toLowerCase()) {
    'cs.ai' ||
    'ai' ||
    'artificial-intelligence' => (tokens.catAI, tokens.catAIText),
    'cs.lg' || 'machine-learning' => (tokens.catLG, tokens.catLGText),
    'cs.cl' || 'nlp' => (tokens.catCL, tokens.catCLText),
    'cs.cv' || 'computer-vision' => (tokens.catCV, tokens.catCVText),
    'cs.ir' || 'information-retrieval' => (tokens.catIR, tokens.catIRText),
    'stat.ml' || 'statistical-ml' => (tokens.catStatML, tokens.catStatMLText),
    _ => (tokens.surface2, tokens.inkSoft),
  };
}

/// Menyusun nama kategori yang dapat dibaca pengguna.
String _humanizeCategory(String category) {
  if (category.isEmpty) return 'Uncategorized';
  return switch (category.toLowerCase()) {
    'machine-learning' || 'cs.lg' => 'Machine Learning',
    'computer-vision' || 'cs.cv' => 'Computer Vision',
    'nlp' || 'cs.cl' => 'NLP',
    'ai' || 'cs.ai' || 'artificial-intelligence' => 'AI',
    'information-retrieval' || 'cs.ir' => 'Information Retrieval',
    'statistical-ml' || 'stat.ml' => 'Statistical ML',
    _ =>
      category
          .replaceAll('-', ' ')
          .split(' ')
          .map((word) {
            if (word.isEmpty) return '';
            return '${word[0].toUpperCase()}${word.substring(1)}';
          })
          .join(' '),
  };
}
