// Membandingkan snapshot kategori utama dan pilihan tanpa menjumlahkan paper lintas kategori.
import 'dashboard_models.dart';

/// Menolak snapshot global yang lebih tua atau bertentangan dengan rincian batch yang sama.
bool globalSnapshotMatchesActive(
  ArxivGlobalSummary? global,
  ArxivDailyCount? active,
) {
  if (global == null) return false;
  if (active == null ||
      active.dataStatus == 'unavailable' ||
      active.announcementDate == null) {
    return true;
  }
  if (global.announcementDate.compareTo(active.announcementDate!) < 0) {
    return false;
  }
  if (global.announcementDate != active.announcementDate) return true;
  if (global.totalUnique < active.count) return false;
  const parents = {
    'cs': 'computer-science',
    'econ': 'economics',
    'eess': 'electrical-engineering-and-systems-science',
    'math': 'mathematics',
    'q-bio': 'quantitative-biology',
    'q-fin': 'quantitative-finance',
    'stat': 'statistics',
  };
  const physics = {
    'astro-ph',
    'cond-mat',
    'gr-qc',
    'hep-ex',
    'hep-lat',
    'hep-ph',
    'hep-th',
    'math-ph',
    'nlin',
    'nucl-ex',
    'nucl-th',
    'physics',
    'quant-ph',
  };
  final counts = {for (final row in global.categories) row.key: row.count};
  for (final row in active.categories) {
    final archive = row.categoryCode.split('.').first;
    final parent =
        parents[archive] ?? (physics.contains(archive) ? 'physics' : null);
    // Jumlah sebuah subkategori tidak boleh melebihi union paper kategori induknya.
    if (parent != null &&
        counts[parent] != null &&
        counts[parent]! < row.count) {
      return false;
    }
  }
  return true;
}
