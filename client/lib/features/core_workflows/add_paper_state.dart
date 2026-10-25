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
      (value: 'https://arxiv.org/abs/2610.04821', label: 'arXiv link'),
    ];

/// Memvalidasi apakah teks masukan berupa ID atau URL arXiv yang sah.
bool isArxivInput(String value) {
  final normalized = value.trim();
  if (RegExp(r'\s').hasMatch(normalized)) {
    return false;
  }
  final identifier = RegExp(r'^([0-9]{4}\.[0-9]{4,5})(?:v([1-9][0-9]*))?$');
  var match = identifier.firstMatch(normalized);
  if (match == null) {
    final uri = Uri.tryParse(normalized);
    if (uri == null ||
        uri.scheme != 'https' ||
        uri.authority != 'arxiv.org' ||
        !const {'', 'download=true'}.contains(uri.query) ||
        !const {'', 'abstract'}.contains(uri.fragment)) {
      return false;
    }
    var path = uri.path;
    if (path.endsWith('/')) {
      path = path.substring(0, path.length - 1);
    }
    if (path.startsWith('/pdf/')) {
      path = path.substring(5);
      if (path.endsWith('.pdf')) {
        path = path.substring(0, path.length - 4);
      }
    } else if (path.startsWith('/abs/')) {
      path = path.substring(5);
    } else {
      return false;
    }
    match = identifier.firstMatch(path);
  }
  if (match == null) {
    return false;
  }
  final month = int.parse(match.group(1)!.substring(2, 4));
  return month >= 1 && month <= 12;
}
