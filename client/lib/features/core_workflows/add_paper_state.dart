// Bagian dari core_workflow_screens: state, model, dan validasi layar Add Paper.
// Nilai divalidasi di sisi klien memakai aturan arXiv yang sama dengan kontrak backend.

part of 'core_workflow_screens.dart';

/// Menetapkan tahap visual layar Add Paper berbasis data respons nyata.
enum AddPaperStage {
  idle,
  checking,
  invalid,
  notFound,
  found,
  duplicateReady,
  duplicateProcessing,
  duplicateDeferred,
  excluded,
  noSource,
  submitting,
  dailyLimit,
  failure,
}

/// Menyimpan hasil submit sukses untuk ditampilkan pada layar Add Submitted.
class AddPaperSubmission {
  const AddPaperSubmission({
    required this.preview,
    required this.pipelineVersion,
    this.paperId,
    this.jobId,
  });

  final ManualArxivPreview preview;
  final String pipelineVersion;
  final String? paperId;
  final String? jobId;
}

/// Daftar contoh format arXiv yang diterima pada validasi sisi klien.
const List<({String value, String label})> addPaperAcceptedFormats =
    <({String value, String label})>[
      (value: '2610.04821', label: 'arXiv ID'),
      (value: 'arxiv.org/abs/2610.04821', label: 'arXiv link'),
    ];

/// Memvalidasi apakah teks masukan berupa ID atau URL arXiv yang sah.
bool isArxivInput(String value) {
  var normalized = value.trim();
  if (normalized.contains('?')) normalized = normalized.split('?').first;
  if (normalized.contains('#')) normalized = normalized.split('#').first;
  while (normalized.endsWith('/')) {
    normalized = normalized.substring(0, normalized.length - 1);
  }
  final identifier = RegExp(r'^\d{4}\.\d{4,5}(?:v\d+)?$');
  final url = RegExp(
    r'^(?:https?://)?arxiv\.org/(?:abs|pdf)/\d{4}\.\d{4,5}(?:v\d+)?(?:\.pdf)?$',
  );
  return identifier.hasMatch(normalized) || url.hasMatch(normalized);
}
