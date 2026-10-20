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
  final VoidCallback onRate;
  final VoidCallback onMenu;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final (categoryColor, _) = _categoryColors(tokens, report.category);
    final formatLabel = report.pipelineVersion.isEmpty
        ? ''
        : reportFormatLabels[report.pipelineVersion] ?? report.pipelineVersion;
    final dateLabel = formatDateYmd(report.publishedAtUtc);

    return Container(
      margin: const EdgeInsets.only(bottom: 12),
      decoration: BoxDecoration(
        color: tokens.surface,
        border: Border.all(color: tokens.border),
        borderRadius: BorderRadius.circular(16),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          AppListRow(
            key: ValueKey('library-open-${report.id}'),
            title: report.title,
            subtitle: report.authors.isEmpty ? null : report.authors,
            trailing: AppIconButton(
              key: ValueKey('library-menu-${report.id}'),
              icon: Icons.more_horiz,
              tooltip: 'Report options',
              onPressed: onMenu,
            ),
            onTap: onOpen,
            showHairline: false,
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 4, 20, 12),
            child: Wrap(
              spacing: 8,
              runSpacing: 8,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: <Widget>[
                AppChip(
                  label: _humanizeCategory(report.category),
                  dotColor: categoryColor,
                ),
                Text(
                  dateLabel,
                  style: TextStyle(fontSize: 12, color: tokens.inkSoft),
                ),
                if (formatLabel.isNotEmpty)
                  AppChip(
                    label: formatLabel,
                    tone: AppChipTone.format,
                    selected: true,
                  ),
                _RatingControl(
                  key: ValueKey('library-rate-${report.id}'),
                  rating: report.rating,
                  onTap: onRate,
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// Menampilkan bintang penilaian dan membuka dialog rating saat ditekan.
class _RatingControl extends StatelessWidget {
  const _RatingControl({super.key, required this.rating, required this.onTap});

  final int? rating;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final filledStars = rating == null ? 0 : (rating! / 2).round().clamp(0, 5);
    return InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(8),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 2, vertical: 4),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: <Widget>[
            ...List.generate(5, (index) {
              final filled = index < filledStars;
              return Icon(
                filled ? Icons.star_rounded : Icons.star_outline_rounded,
                size: 15,
                color: filled ? tokens.copper : tokens.inkFaint,
              );
            }),
            const SizedBox(width: 4),
            Text(
              rating == null ? 'Rate' : '$rating/10',
              style: TextStyle(
                fontSize: 12.5,
                fontWeight: FontWeight.w600,
                color: rating == null ? tokens.steelText : tokens.ink,
              ),
            ),
          ],
        ),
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
