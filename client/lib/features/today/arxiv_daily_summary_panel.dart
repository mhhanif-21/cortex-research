// Memisahkan delapan domain global dan hitungan pilihan subkategori akun.
import 'package:flutter/material.dart';
import '../../core/ui/app_rows.dart';
import '../../core/utils/date_time.dart';
import 'dashboard_models.dart';

/// Menampilkan data sumber nyata dengan tanggal dan status kesegaran yang jelas.
class ArxivDailySummaryPanel extends StatelessWidget {
  /// Mengikat dua snapshot yang berbeda tanpa menjumlahkan himpunan tumpang tindih.
  const ArxivDailySummaryPanel({
    super.key,
    required this.global,
    required this.active,
  });
  final ArxivGlobalSummary? global;
  final ArxivDailyCount? active;

  /// Menjaga nama domain dan subkategori panjang tetap utuh pada font besar.
  Widget _countRow({
    required Key key,
    required String label,
    required int count,
  }) => Padding(
    key: key,
    padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 12),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Expanded(child: Text(label)),
        const SizedBox(width: 12),
        Text('$count'),
      ],
    ),
  );

  /// Menyusun nama kategori utama serta rincian subkategori aktif terpisah.
  @override
  Widget build(BuildContext context) {
    final worldwide = global;
    final selected = active;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const AppSectionHeader(title: 'New arXiv papers today'),
        if (worldwide == null)
          const Text('Global category counts are not available yet.')
        else ...[
          Text(
            '${worldwide.totalUnique} unique new papers',
            key: const ValueKey('arxiv-global-total'),
          ),
          Text(
            'Announcements: ${worldwide.announcementDate} · ${worldwide.sourceTimezone}',
          ),
          Text('Data status: ${worldwide.dataStatus}'),
          const SizedBox(height: 8),
          for (final group in worldwide.categories)
            _countRow(
              key: ValueKey('arxiv-main-category-${group.key}'),
              label: group.name,
              count: group.count,
            ),
        ],
        const SizedBox(height: 16),
        const AppSectionHeader(title: 'Your active subcategories'),
        if (selected == null || selected.dataStatus == 'unavailable')
          const Text(
            'Active subcategory counts are not available yet.',
            key: ValueKey('today-arxiv-count-unavailable'),
          )
        else ...[
          Text('${selected.categories.length} active subcategories'),
          Text(
            '${selected.count} unique new papers in your active subcategories',
            key: const ValueKey('arxiv-active-total'),
          ),
          Text(
            'Announcements: ${selected.announcementDate ?? selected.localDate} · ${selected.timezone}',
          ),
          Text('Data status: ${selected.dataStatus}'),
          for (final category in selected.categories)
            _countRow(
              key: ValueKey('today-arxiv-category-${category.categoryCode}'),
              label: category.name == null
                  ? category.categoryCode
                  : '${category.name} (${category.categoryCode})',
              count: category.count,
            ),
          const Text(
            'A paper can appear in more than one subcategory. Totals count unique papers.',
          ),
          AppListRow(
            key: const ValueKey('today-arxiv-updated-at'),
            title: 'arXiv data updated',
            subtitle: formatAuditTimestamp(selected.updatedAt),
          ),
        ],
      ],
    );
  }
}
