// Sumber tunggal label status paper untuk kartu riwayat dan layar alur kerja Core.

import 'today_models.dart';

/// Label tampilan kanonik berbahasa Inggris untuk status paper daftar harian.
String paperStatusLabel(PaperStatus status) {
  switch (status) {
    case PaperStatus.newPaper:
      return 'Skipped by AI';
    case PaperStatus.selectedByAi:
      return 'Selected by AI';
    case PaperStatus.accepted:
      return 'Accepted';
    case PaperStatus.processing:
      return 'Processing';
    case PaperStatus.deferred:
      return 'Deferred';
    case PaperStatus.rejected:
      return 'Rejected';
    case PaperStatus.reportFailed:
      return 'Failed';
  }
}

/// Label ringkas lencana ringkasan riwayat daftar harian.
String paperStatusSummaryLabel(PaperStatus status) => paperStatusLabel(status);

/// Pesan indikator status terjemahan saat abstrak Inggris dipakai sebagai fallback.
String? translationStatusNotice(String? status) {
  return switch (status) {
    'translation_pending' => 'Translation pending, showing English abstract',
    'translation_unavailable' =>
      'Translation unavailable, showing English abstract',
    _ => null,
  };
}

/// Jumlah paper per status untuk lencana ringkasan riwayat daftar harian.
class PaperStatusCount {
  const PaperStatusCount({required this.status, required this.count});

  final PaperStatus status;
  final int count;
}

/// Menghitung jumlah paper per status sesuai urutan tampilan ringkasan.
List<PaperStatusCount> summarizePaperStatuses(Iterable<DailyPaper> papers) {
  int countWhere(PaperStatus status) =>
      papers.where((paper) => paper.status == status).length;
  return <PaperStatusCount>[
    PaperStatusCount(
      status: PaperStatus.accepted,
      count: countWhere(PaperStatus.accepted),
    ),
    PaperStatusCount(
      status: PaperStatus.processing,
      count: countWhere(PaperStatus.processing),
    ),
    PaperStatusCount(
      status: PaperStatus.deferred,
      count: countWhere(PaperStatus.deferred),
    ),
    PaperStatusCount(
      status: PaperStatus.rejected,
      count: countWhere(PaperStatus.rejected),
    ),
    PaperStatusCount(
      status: PaperStatus.reportFailed,
      count: countWhere(PaperStatus.reportFailed),
    ),
    PaperStatusCount(
      status: PaperStatus.selectedByAi,
      count: countWhere(PaperStatus.selectedByAi),
    ),
    PaperStatusCount(
      status: PaperStatus.newPaper,
      count: countWhere(PaperStatus.newPaper),
    ),
  ];
}

/// Label status paper dari nilai mentah backend untuk layar alur kerja Core.
String workflowPaperStatusLabel(String status) {
  return switch (status.toLowerCase()) {
    'offered' || 'discovered' || 'pending_triage' => 'Ready for Review',
    'accepted' => 'Accepted',
    'deferred' => 'Deferred',
    'rejected' => 'Rejected',
    'completed' => 'Report Ready',
    _ => status,
  };
}
