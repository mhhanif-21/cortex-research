// Purpose: mendefinisikan permukaan API laporan klien berversi yang aman.
// Model ini sengaja mengecualikan plan, prompt, checkpoint, dan artefak percobaan penyedia yang bukan data pembaca laporan publik.

const htmlSinglePaperV2 = 'html_single_paper_v2';
const proseSummaryV1 = 'prose_summary_v1';
const aspectMatrixV1 = 'aspect_matrix_v1';
const numberFactsV1 = 'number_facts_v1';
const criticalReviewV1 = 'critical_review_v1';

const supportedPipelineVersions = <String>{
  htmlSinglePaperV2,
  proseSummaryV1,
  aspectMatrixV1,
  numberFactsV1,
  criticalReviewV1,
};

const readablePipelineVersions = <String>{
  ...supportedPipelineVersions,
  'custom_format_v1',
};

const reportFormatLabels = <String, String>{
  'custom_format_v1': 'Custom format',
  htmlSinglePaperV2: 'Source Readthrough',
  proseSummaryV1: 'Prose Summary',
  aspectMatrixV1: 'Aspect Matrix',
  numberFactsV1: 'Number Facts',
  criticalReviewV1: 'Critical Review',
};

enum ReportGenerationStatus { queued, running, retryable, succeeded, failed }

class ReportGenerationSubmission {
  const ReportGenerationSubmission({
    required this.jobId,
    required this.paperId,
    required this.pipelineVersion,
    this.formatId,
    this.formatRevision,
    required this.status,
  });

  final String jobId;
  final String paperId;
  final String pipelineVersion;
  final String? formatId;
  final int? formatRevision;
  final ReportGenerationStatus status;
}

class ReportGenerationState {
  const ReportGenerationState({
    required this.jobId,
    required this.paperId,
    required this.pipelineVersion,
    this.formatId,
    this.formatRevision,
    required this.status,
    this.updatedAt,
    this.reportId,
    this.failureCode,
    this.nextAttemptAt,
    this.attemptsToday,
    this.maxAttemptsPerDay,
    this.canRetryNow,
    this.errorReason,
    this.paperTitle,
    this.paperAuthors = const <String>[],
  });

  final String jobId;
  final String paperId;
  final String pipelineVersion;
  final String? formatId;
  final int? formatRevision;
  final ReportGenerationStatus status;

  /// Waktu pembaruan dari Core; null selama state hanya proyeksi klien.
  final DateTime? updatedAt;
  final String? reportId;
  final String? failureCode;
  final DateTime? nextAttemptAt;
  final int? attemptsToday;
  final int? maxAttemptsPerDay;
  final bool? canRetryNow;
  final String? errorReason;
  final String? paperTitle;
  final List<String> paperAuthors;

  bool get isTerminal =>
      status == ReportGenerationStatus.succeeded ||
      status == ReportGenerationStatus.failed;
}

class ReportArtifactRead {
  const ReportArtifactRead({
    required this.reportId,
    required this.paperId,
    required this.pipelineVersion,
    this.formatId,
    this.formatRevision,
    required this.markdownContent,
    this.formatLabel,
    this.document,
    this.htmlContent,
    this.renderedHtmlHash,
    this.signal = const <String, Object?>{},
    this.rating,
    required this.generatedAt,
  });

  final String reportId;
  final String paperId;
  final String pipelineVersion;
  final String? formatId;
  final int? formatRevision;
  final String markdownContent;
  final String? formatLabel;
  final Map<String, Object?>? document;
  final String? htmlContent;
  final String? renderedHtmlHash;
  final Map<String, Object?> signal;
  final int? rating;
  final DateTime generatedAt;
}

class ReportFormatItem {
  const ReportFormatItem({
    required this.reportId,
    required this.pipelineVersion,
    this.formatId,
    this.formatRevision,
    required this.formatLabel,
    required this.generatedAt,
  });

  final String reportId;
  final String pipelineVersion;
  final String? formatId;
  final int? formatRevision;
  final String formatLabel;
  final DateTime generatedAt;
}

class ReportFormats {
  const ReportFormats({required this.items});

  final List<ReportFormatItem> items;
}

class ReportLibraryItem {
  const ReportLibraryItem({
    required this.reportId,
    required this.paperId,
    required this.status,
    required this.summary,
    this.pipelineVersion,
    required this.signalRefs,
    required this.generatedAt,
    required this.version,
    this.title,
    this.authors = const <String>[],
    this.categories = const <String>[],
    this.relevanceTags = const <String>[],
    this.contributionTypes = const <String>[],
    this.rating,
  });

  final String reportId;
  final String paperId;
  final String status;
  final String summary;
  final String? pipelineVersion;
  final List<String> signalRefs;
  final DateTime generatedAt;
  final int version;
  final String? title;
  final List<String> authors;
  final List<String> categories;
  final List<String> relevanceTags;
  final List<String> contributionTypes;
  final int? rating;
}

class ReportLibraryPage {
  const ReportLibraryPage({required this.items, this.nextCursor});

  final List<ReportLibraryItem> items;
  final String? nextCursor;
}

/// Mewakili pilihan filter yang dihitung dari seluruh pustaka akun.
class ReportFacets {
  const ReportFacets({required this.categories, required this.formats});

  final List<String> categories;
  final List<ReportFacetFormat> formats;
}

/// Menyimpan versi pipeline dan label format pada facet pustaka.
class ReportFacetFormat {
  const ReportFacetFormat({
    required this.pipelineVersion,
    this.formatId,
    required this.formatLabel,
  });

  final String pipelineVersion;
  final String? formatId;
  final String formatLabel;
}
