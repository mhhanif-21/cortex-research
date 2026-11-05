// Menampilkan hitungan arXiv per kategori atau subkategori pilihan tanpa menghitung ulang total.
import 'package:flutter/material.dart';
import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/research_design.dart';
import '../../core/utils/date_time.dart';
import 'dashboard_models.dart';
import 'arxiv_snapshot_consistency.dart';

/// Memilih cakupan All atau My topics dari dua snapshot server yang berbeda.
class ArxivDailySummaryPanel extends StatefulWidget {
  /// Mengikat snapshot opsional agar data tidak tersedia tidak dianggap nol.
  const ArxivDailySummaryPanel({
    super.key,
    required this.global,
    required this.active,
    this.onRefresh,
  });
  final ArxivGlobalSummary? global;
  final ArxivDailyCount? active;
  final VoidCallback? onRefresh;

  /// Menyimpan pilihan cakupan dan pengungkapan rincian hanya pada layar.
  @override
  State<ArxivDailySummaryPanel> createState() => _ArxivDailySummaryPanelState();
}

/// Menjaga total unik asli sambil mengurutkan breakdown untuk keterbacaan.
class _ArxivDailySummaryPanelState extends State<ArxivDailySummaryPanel> {
  late bool _mine = widget.global == null && widget.active != null;
  bool _expanded = false;

  /// Mengambil identitas dan hitungan nyata dari cakupan yang dipilih.
  List<(String, String, int)> get _counts => _mine
      ? [
          for (final item
              in widget.active?.categories ?? <ArxivCategoryCount>[])
            (
              'today-arxiv-category-${item.categoryCode}',
              item.name ?? item.categoryCode,
              item.count,
            ),
        ]
      : [
          for (final item
              in widget.global?.categories ?? <ArxivMainCategoryCount>[])
            ('arxiv-main-category-${item.key}', item.name, item.count),
        ];

  /// Menampilkan kategori teratas dan rincian lengkap tanpa menggandakan paper lintas kategori.
  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final available = _mine
        ? widget.active != null && widget.active!.dataStatus != 'unavailable'
        : globalSnapshotMatchesActive(widget.global, widget.active);
    final counts = _counts;
    final positive = counts.where((row) => row.$3 > 0).toList()
      ..sort((a, b) => b.$3.compareTo(a.$3));
    final visible = _expanded ? positive : positive.take(3);
    final zeros = counts
        .where((row) => row.$3 == 0)
        .map((row) => row.$2)
        .toList();
    final total = _mine ? widget.active?.count : widget.global?.totalUnique;
    final date = _mine
        ? widget.active?.announcementDate
        : widget.global?.announcementDate;
    return Column(
      key: const ValueKey('today-arxiv-details'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Wrap(
          alignment: WrapAlignment.spaceBetween,
          crossAxisAlignment: WrapCrossAlignment.center,
          spacing: 12,
          runSpacing: 12,
          children: [
            Text(
              'New on arXiv',
              key: const ValueKey('today-arxiv-toggle'),
              style: researchTitleStyle(context, size: 20, height: 1.1),
            ),
            SizedBox(
              width: 180,
              child: SegmentedButton<bool>(
                showSelectedIcon: false,
                style: SegmentedButton.styleFrom(
                  backgroundColor: tokens.surface2,
                  foregroundColor: tokens.inkSoft,
                  selectedBackgroundColor: tokens.surface,
                  selectedForegroundColor: tokens.ink,
                  side: BorderSide.none,
                ),
                segments: const [
                  ButtonSegment(value: false, label: Text('All')),
                  ButtonSegment(value: true, label: Text('My topics')),
                ],
                selected: {_mine},
                onSelectionChanged: (value) => setState(() {
                  _mine = value.single;
                  _expanded = false;
                }),
              ),
            ),
          ],
        ),
        const SizedBox(height: 14),
        ResearchCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              ResearchEyebrow(
                _mine
                    ? 'In your selected subcategories'
                    : 'Across all arXiv categories',
              ),
              const SizedBox(height: 8),
              if (!available) ...[
                Text(
                  _mine
                      ? 'Paper counts for your selections are not available yet.'
                      : widget.global == null
                      ? 'New paper counts are not available yet.'
                      : 'Counts for all categories are not ready yet. Check My topics for your selected subcategories.',
                  key: const ValueKey('today-arxiv-count-unavailable'),
                ),
                if (widget.onRefresh != null)
                  TextButton(
                    onPressed: widget.onRefresh,
                    child: const Text('Refresh counts'),
                  ),
              ] else ...[
                Text.rich(
                  TextSpan(
                    children: [
                      TextSpan(text: '$total'),
                      TextSpan(
                        text: total == 1 ? ' new paper' : ' new papers',
                        style: TextStyle(
                          fontFamily: Theme.of(
                            context,
                          ).textTheme.bodyMedium?.fontFamily,
                          fontSize: 13 * researchTextScale(context),
                        ),
                      ),
                    ],
                  ),
                  key: ValueKey(
                    _mine ? 'arxiv-active-total' : 'arxiv-global-total',
                  ),
                  style: researchTitleStyle(context, size: 32, height: 1),
                ),
                if (date != null) ...[
                  const SizedBox(height: 4),
                  Text(
                    date == formatDateYmd(DateTime.now())
                        ? 'New papers for $date'
                        : 'Latest available: $date',
                    style: TextStyle(fontSize: 12, color: tokens.inkSoft),
                  ),
                ],
                const SizedBox(height: 14),
                for (final row in visible)
                  Padding(
                    key: ValueKey(row.$1),
                    padding: const EdgeInsets.symmetric(vertical: 8),
                    child: Column(
                      children: [
                        Row(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Expanded(
                              child: Text(
                                row.$2,
                                style: TextStyle(color: tokens.ink2),
                              ),
                            ),
                            const SizedBox(width: 12),
                            Text(
                              '${row.$3}',
                              style: TextStyle(
                                color: tokens.ink,
                                fontFamily: 'JetBrainsMono',
                                fontWeight: FontWeight.w500,
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 7),
                        ExcludeSemantics(
                          child: LinearProgressIndicator(
                            value: row.$3 / positive.first.$3,
                            minHeight: 3,
                            borderRadius: BorderRadius.circular(2),
                          ),
                        ),
                      ],
                    ),
                  ),
                if (positive.length > 3)
                  TextButton(
                    key: const ValueKey('arxiv-expand-counts'),
                    onPressed: () => setState(() => _expanded = !_expanded),
                    child: Text(
                      _expanded ? 'Show fewer' : 'Show all ${positive.length}',
                    ),
                  ),
                if (zeros.isNotEmpty && (_expanded || positive.length <= 3))
                  Text(
                    'No papers in ${zeros.join(', ')}${date == null ? '' : ' on $date'}.',
                    style: TextStyle(
                      fontSize: 12,
                      height: 1.5,
                      color: tokens.inkSoft,
                    ),
                  ),
              ],
            ],
          ),
        ),
      ],
    );
  }
}
