// Bagian komponen tampilan privat layar pustaka: kotak cari, switch, kartu, pil, dan bintang.
part of 'library_screen.dart';

// Search box with Clear Button (x)

class _SearchBox extends StatelessWidget {
  const _SearchBox({required this.controller, required this.onChanged});

  final TextEditingController controller;
  final ValueChanged<String> onChanged;

  @override
  Widget build(BuildContext context) {
    return Container(
      decoration: BoxDecoration(
        color: AppColors.surface2,
        border: Border.all(color: AppColors.border),
        borderRadius: BorderRadius.circular(11),
      ),
      child: TextField(
        key: const ValueKey('library-search'),
        controller: controller,
        onChanged: onChanged,
        style: GoogleFonts.ibmPlexSans(fontSize: 13.5, color: AppColors.ink),
        decoration: InputDecoration(
          hintText: 'Search reports...',
          hintStyle: GoogleFonts.ibmPlexSans(
            fontSize: 13.5,
            color: AppColors.inkFaint,
          ),
          prefixIcon: const Icon(
            Icons.search_rounded,
            color: AppColors.inkSoft,
            size: 20,
          ),
          suffixIcon: ValueListenableBuilder<TextEditingValue>(
            valueListenable: controller,
            builder: (context, value, child) {
              if (value.text.isEmpty) return const SizedBox.shrink();
              return IconButton(
                icon: const Icon(
                  Icons.clear,
                  size: 18,
                  color: AppColors.inkFaint,
                ),
                tooltip: 'Clear search',
                onPressed: () {
                  controller.clear();
                  onChanged('');
                },
              );
            },
          ),
          border: InputBorder.none,
          enabledBorder: InputBorder.none,
          focusedBorder: InputBorder.none,
          filled: false,
          contentPadding: const EdgeInsets.symmetric(
            horizontal: 14,
            vertical: 13,
          ),
        ),
      ),
    );
  }
}

// High-rated switch

class _HighRatedSwitch extends StatelessWidget {
  const _HighRatedSwitch({required this.value, required this.onChanged});

  final bool value;
  final ValueChanged<bool> onChanged;

  @override
  Widget build(BuildContext context) {
    return Container(
      decoration: BoxDecoration(
        color: AppColors.surface,
        borderRadius: BorderRadius.circular(11),
        border: Border.all(color: AppColors.border),
      ),
      child: SwitchListTile(
        title: Text(
          'Rating 8 or higher',
          style: GoogleFonts.ibmPlexSans(
            fontSize: 13,
            fontWeight: FontWeight.w500,
            color: AppColors.ink,
          ),
        ),
        subtitle: Text(
          'Show the highest-rated reports',
          style: GoogleFonts.ibmPlexSans(
            fontSize: 11.5,
            color: AppColors.inkFaint,
          ),
        ),
        value: value,
        activeThumbColor: AppColors.copper,
        contentPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 2),
        onChanged: onChanged,
      ),
    );
  }
}

// Report card with 5-star rating & delete confirmation

class _ReportCard extends StatelessWidget {
  const _ReportCard({
    super.key,
    required this.report,
    required this.onOpen,
    required this.onGenerate,
    required this.onRate,
    required this.onDelete,
  });

  final LibraryReport report;
  final VoidCallback onOpen;
  final VoidCallback onGenerate;
  final VoidCallback onRate;
  final VoidCallback onDelete;

  String _humanizeCategory(String category) {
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
            .map(
              (w) => w.isEmpty ? '' : '${w[0].toUpperCase()}${w.substring(1)}',
            )
            .join(' '),
    };
  }

  String _humanizeContribution(String contribution) {
    return switch (contribution.toLowerCase()) {
      'method' || 'metodologis' => 'Methodological',
      'empirical' || 'empiris' => 'Empirical',
      'theoretical' || 'teoretis' => 'Theoretical',
      'application' || 'aplikasi' => 'Application',
      'survey' || 'tinjauan' => 'Survey / Review',
      _ => contribution,
    };
  }

  Future<void> _confirmDelete(BuildContext context) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        backgroundColor: AppColors.surface,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(14),
          side: const BorderSide(color: AppColors.border),
        ),
        title: Text(
          'Delete report?',
          style: GoogleFonts.sourceSerif4(
            fontSize: 18,
            fontWeight: FontWeight.w600,
            color: AppColors.ink,
          ),
        ),
        content: Text(
          '"${report.title}" will be removed from your library.',
          style: GoogleFonts.ibmPlexSans(
            fontSize: 13,
            color: AppColors.inkSoft,
          ),
        ),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            style: FilledButton.styleFrom(
              backgroundColor: AppColors.terracotta,
              foregroundColor: AppColors.onCopper,
            ),
            onPressed: () => Navigator.of(dialogContext).pop(true),
            child: const Text('Delete'),
          ),
        ],
      ),
    );
    if (confirmed == true) {
      onDelete();
    }
  }

  @override
  Widget build(BuildContext context) {
    final (catBg, _) = AppColors.categoryColors(report.category);
    final catName = _humanizeCategory(report.category);
    final contribName = _humanizeContribution(report.contributionType);
    final dateStr = formatDateYmd(report.publishedAtUtc);

    return Semantics(
      container: true,
      label:
          '${report.title}, category ${report.category}, '
          'contribution ${report.contributionType}, '
          'rating ${report.rating ?? 'not rated'}',
      child: Container(
        margin: const EdgeInsets.only(bottom: 12),
        decoration: BoxDecoration(
          color: AppColors.surface,
          border: Border.all(color: AppColors.border),
          borderRadius: BorderRadius.circular(14),
        ),
        child: ClipRRect(
          borderRadius: BorderRadius.circular(14),
          child: IntrinsicHeight(
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                // Colored swatch
                Container(width: 6, decoration: BoxDecoration(color: catBg)),

                // Card body
                Expanded(
                  child: Padding(
                    padding: const EdgeInsets.fromLTRB(14, 14, 14, 12),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        // Title
                        Text(
                          report.title,
                          style: GoogleFonts.sourceSerif4(
                            fontSize: 14.5,
                            fontWeight: FontWeight.w600,
                            color: AppColors.ink,
                            height: 1.35,
                          ),
                        ),
                        const SizedBox(height: 5),

                        // Meta: authors · date
                        Text(
                          '${report.authors} · $dateStr',
                          style: GoogleFonts.ibmPlexMono(
                            fontSize: 10.6,
                            color: AppColors.inkSoft,
                          ),
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                        ),
                        const SizedBox(height: 10),

                        // Badges & 5-star rating row
                        Wrap(
                          spacing: 6,
                          runSpacing: 6,
                          crossAxisAlignment: WrapCrossAlignment.center,
                          children: <Widget>[
                            _Pill(
                              label: contribName,
                              bg: AppColors.copperTint,
                              fg: AppColors.copper,
                              hasBorder: false,
                            ),
                            _Pill(
                              label: catName,
                              bg: AppColors.surface2,
                              fg: AppColors.inkSoft,
                              hasBorder: true,
                            ),
                            _StarRating(rating: report.rating),
                          ],
                        ),
                        const SizedBox(height: 12),

                        const Divider(height: 1, color: AppColors.borderSoft),
                        const SizedBox(height: 10),

                        // Action row
                        Row(
                          children: <Widget>[
                            FilledButton.icon(
                              key: ValueKey('library-open-${report.id}'),
                              style: FilledButton.styleFrom(
                                backgroundColor: AppColors.copper,
                                foregroundColor: AppColors.onCopper,
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 14,
                                  vertical: 10,
                                ),
                                textStyle: GoogleFonts.ibmPlexSans(
                                  fontSize: 12.5,
                                  fontWeight: FontWeight.w600,
                                ),
                                shape: RoundedRectangleBorder(
                                  borderRadius: BorderRadius.circular(9),
                                ),
                              ),
                              icon: const Icon(
                                Icons.chrome_reader_mode_outlined,
                                size: 15,
                              ),
                              onPressed: onOpen,
                              label: const Text('Read report'),
                            ),
                            const SizedBox(width: 6),
                            IconButton(
                              key: ValueKey('library-generate-${report.id}'),
                              tooltip: 'Generate another format',
                              onPressed: onGenerate,
                              icon: const Icon(Icons.add_circle_outline),
                            ),
                            const Spacer(),
                            TextButton.icon(
                              key: ValueKey('library-rate-${report.id}'),
                              icon: const Icon(
                                Icons.star_outline_rounded,
                                size: 15,
                              ),
                              onPressed: onRate,
                              label: const Text('Rate'),
                            ),
                            IconButton(
                              key: ValueKey('library-delete-${report.id}'),
                              icon: const Icon(
                                Icons.delete_outline_rounded,
                                size: 18,
                              ),
                              tooltip: 'Delete',
                              color: AppColors.inkSoft,
                              onPressed: () => _confirmDelete(context),
                            ),
                          ],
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
    );
  }
}

// Pill badge

class _Pill extends StatelessWidget {
  const _Pill({
    required this.label,
    required this.bg,
    required this.fg,
    required this.hasBorder,
  });

  final String label;
  final Color bg;
  final Color fg;
  final bool hasBorder;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(20),
        border: hasBorder ? Border.all(color: AppColors.border) : null,
      ),
      child: Text(
        label,
        style: GoogleFonts.ibmPlexSans(
          fontSize: 11,
          fontWeight: FontWeight.w500,
          color: fg,
        ),
      ),
    );
  }
}

// 5-Star rating component

class _StarRating extends StatelessWidget {
  const _StarRating({required this.rating});

  final int? rating;

  @override
  Widget build(BuildContext context) {
    // Rating 1-10 mapped to 5 stars
    final filledStars = rating != null ? (rating! / 2).round().clamp(0, 5) : 0;

    return Row(
      mainAxisSize: MainAxisSize.min,
      children: <Widget>[
        ...List.generate(5, (index) {
          final isFilled = index < filledStars;
          return Icon(
            isFilled ? Icons.star_rounded : Icons.star_outline_rounded,
            size: 15,
            color: isFilled
                ? AppColors.copper
                : AppColors.inkFaint.withValues(alpha: 0.5),
          );
        }),
        const SizedBox(width: 4),
        Text(
          rating != null ? '$rating/10' : 'Not rated',
          style: GoogleFonts.ibmPlexMono(
            fontSize: 10.6,
            fontWeight: FontWeight.w600,
            color: rating != null ? AppColors.copper : AppColors.inkFaint,
          ),
        ),
      ],
    );
  }
}
