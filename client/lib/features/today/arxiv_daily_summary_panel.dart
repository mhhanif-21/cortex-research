// Menampilkan ringkasan paper baru dengan bahasa produk dan rincian kategori ringkas.
import 'package:flutter/material.dart';
import '../../core/theme/app_theme_tokens.dart';
import '../../core/utils/date_time.dart';
import 'dashboard_models.dart';

/// Memisahkan hitungan seluruh arXiv dan paper pada subkategori pilihan pengguna.
class ArxivDailySummaryPanel extends StatelessWidget {
  /// Mengikat dua snapshot tanpa mengubah hitungan atau membuat nol buatan.
  const ArxivDailySummaryPanel({
    super.key,
    required this.global,
    required this.active,
  });
  final ArxivGlobalSummary? global;
  final ArxivDailyCount? active;

  /// Mempertahankan nama panjang dan angka dalam satu baris yang dapat bertambah tinggi.
  Widget _countRow({
    required Key key,
    required String label,
    required int count,
  }) => Padding(
    key: key,
    padding: const EdgeInsets.symmetric(vertical: 8),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Expanded(child: Text(label)),
        const SizedBox(width: 12),
        Text('$count', style: const TextStyle(fontWeight: FontWeight.w600)),
      ],
    ),
  );

  /// Memberi tanggal singkat hanya bila angka bukan berasal dari hari kalender saat ini.
  Widget _dateNote(String? date, String status) {
    if (date != null && date != formatDateYmd(DateTime.now())) {
      return Text('Latest available: $date');
    }
    if (status == 'stale') {
      return const Text('Showing the latest available counts.');
    }
    return const SizedBox.shrink();
  }

  /// Mengelompokkan judul, total, dan daftar dalam kartu yang konsisten.
  Widget _section(BuildContext context, String title, List<Widget> children) {
    final tokens = context.appThemeTokens;
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: tokens.surface,
        border: Border.all(color: tokens.border),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(title, style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: 8),
          ...children,
        ],
      ),
    );
  }

  /// Menyajikan data tersedia, tertunda, dan kosong tanpa metadata diagnostik.
  @override
  Widget build(BuildContext context) {
    final worldwide = global;
    final selected = active;
    final today = formatDateYmd(DateTime.now());
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _section(
          context,
          worldwide == null || worldwide.announcementDate == today
              ? 'New arXiv papers today'
              : 'New arXiv papers',
          [
            if (worldwide == null)
              const Text('New paper counts are not available yet.')
            else ...[
              Text(
                '${worldwide.totalUnique} new papers',
                key: const ValueKey('arxiv-global-total'),
                style: Theme.of(context).textTheme.titleLarge,
              ),
              _dateNote(worldwide.announcementDate, worldwide.dataStatus),
              const SizedBox(height: 8),
              for (final group in worldwide.categories)
                _countRow(
                  key: ValueKey('arxiv-main-category-${group.key}'),
                  label: group.name,
                  count: group.count,
                ),
            ],
          ],
        ),
        const SizedBox(height: 12),
        _section(context, 'New papers in your selected subcategories', [
          if (selected == null || selected.dataStatus == 'unavailable')
            const Text(
              'Paper counts for your selections are not available yet.',
              key: ValueKey('today-arxiv-count-unavailable'),
            )
          else ...[
            Text(
              '${selected.count} new papers',
              key: const ValueKey('arxiv-active-total'),
              style: Theme.of(context).textTheme.titleLarge,
            ),
            _dateNote(selected.announcementDate, selected.dataStatus),
            const SizedBox(height: 8),
            for (final category in selected.categories)
              _countRow(
                key: ValueKey('today-arxiv-category-${category.categoryCode}'),
                label: category.name ?? category.categoryCode,
                count: category.count,
              ),
          ],
        ]),
      ],
    );
  }
}
