// Menyimpan konteks laporan yang dibutuhkan alur export PDF.
// Nilai diambil dari laporan nyata sehingga tidak ada data karangan.

import 'export_port.dart';

/// Menyimpan konteks laporan untuk header dan opsi export PDF.
class ExportReportContext {
  /// Membuat konteks laporan dengan metadata nyata laporan aktif.
  const ExportReportContext({
    required this.reportId,
    required this.title,
    required this.pipelineVersion,
    this.arxivId,
    this.category,
    this.readMinutes,
    this.highlightCount = 0,
    this.estimatedPages,
  });

  final String reportId;
  final String title;
  final String pipelineVersion;
  final String? arxivId;
  final String? category;
  final int? readMinutes;
  final int highlightCount;
  final int? estimatedPages;

  /// Menyusun opsi awal memakai format laporan aktif dan preferensi default.
  ExportOptions initialOptions() => ExportOptions(
    pipelineVersion: pipelineVersion,
    appearance: ExportAppearance.cleanWhite,
    pageSize: ExportPageSize.a4,
    includeHighlights: highlightCount > 0,
  );

  /// Menyusun subjudul ringkas memakai metadata yang benar-benar tersedia.
  String get summaryLine {
    final parts = <String>[
      if (arxivId != null && arxivId!.isNotEmpty) 'arXiv $arxivId',
      if (readMinutes != null) '$readMinutes min read',
      if (category != null && category!.isNotEmpty) category!,
    ];
    return parts.join(' · ');
  }
}
