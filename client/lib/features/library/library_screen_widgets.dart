// Bagian komponen tampilan privat layar pustaka: kotak cari, kartu, pil, dan bintang.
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
        color: Theme.of(context).colorScheme.surfaceContainer,
        border: Border.all(color: Theme.of(context).colorScheme.outline),
        borderRadius: BorderRadius.circular(11),
      ),
      child: TextField(
        key: const ValueKey('library-search'),
        controller: controller,
        onChanged: onChanged,
        style: Theme.of(context).textTheme.bodyLarge,
        decoration: InputDecoration(
          hintText: 'Search reports...',
          hintStyle: Theme.of(context).textTheme.bodyLarge?.copyWith(
            color: Theme.of(context).colorScheme.onSurfaceVariant,
          ),
          prefixIcon: const Icon(Icons.search_rounded, size: 20),
          suffixIcon: ValueListenableBuilder<TextEditingValue>(
            valueListenable: controller,
            builder: (context, value, child) {
              if (value.text.isEmpty) return const SizedBox.shrink();
              return IconButton(
                icon: const Icon(Icons.clear, size: 18),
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
    final colors = Theme.of(context).colorScheme;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        backgroundColor: colors.surface,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(14),
          side: BorderSide(color: colors.outline),
        ),
        title: Text(
          'Delete report?',
          style: Theme.of(dialogContext).textTheme.titleLarge,
        ),
        content: Text(
          '"${report.title}" will be removed from your library.',
          style: Theme.of(dialogContext).textTheme.bodyMedium,
        ),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            style: FilledButton.styleFrom(
              backgroundColor: colors.error,
              foregroundColor: colors.onError,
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
    final colors = Theme.of(context).colorScheme;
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
          color: colors.surface,
          border: Border.all(color: colors.outline),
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
                          style: Theme.of(context).textTheme.titleMedium,
                        ),
                        const SizedBox(height: 5),

                        // Meta: authors · date
                        Text(
                          '${report.authors} · $dateStr',
                          style: Theme.of(context).textTheme.bodySmall,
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
                              bg: colors.primaryContainer,
                              fg: colors.primary,
                              hasBorder: false,
                            ),
                            _Pill(
                              label: catName,
                              bg: colors.surfaceContainer,
                              fg: colors.onSurfaceVariant,
                              hasBorder: true,
                            ),
                            if (report.pipelineVersion.isNotEmpty)
                              _Pill(
                                label:
                                    reportFormatLabels[report
                                        .pipelineVersion] ??
                                    report.pipelineVersion,
                                bg: colors.secondaryContainer,
                                fg: colors.secondary,
                                hasBorder: false,
                              ),
                            _StarRating(rating: report.rating),
                          ],
                        ),
                        const SizedBox(height: 12),

                        const Divider(height: 1),
                        const SizedBox(height: 10),

                        // Action row
                        Wrap(
                          spacing: 4,
                          runSpacing: 4,
                          crossAxisAlignment: WrapCrossAlignment.center,
                          children: <Widget>[
                            FilledButton.icon(
                              key: ValueKey('library-open-${report.id}'),
                              style: FilledButton.styleFrom(
                                backgroundColor: colors.primary,
                                foregroundColor: colors.onPrimary,
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 14,
                                  vertical: 10,
                                ),
                                textStyle: Theme.of(
                                  context,
                                ).textTheme.labelLarge,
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
                              color: colors.onSurfaceVariant,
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
        border: hasBorder
            ? Border.all(color: Theme.of(context).colorScheme.outline)
            : null,
      ),
      child: Text(
        label,
        style: Theme.of(context).textTheme.labelSmall?.copyWith(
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
    final colors = Theme.of(context).colorScheme;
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
                ? colors.primary
                : colors.onSurfaceVariant.withValues(alpha: 0.5),
          );
        }),
        const SizedBox(width: 4),
        Text(
          rating != null ? '$rating/10' : 'Not rated',
          style: Theme.of(context).textTheme.labelSmall?.copyWith(
            fontWeight: FontWeight.w600,
            color: rating != null ? colors.primary : colors.onSurfaceVariant,
          ),
        ),
      ],
    );
  }
}
