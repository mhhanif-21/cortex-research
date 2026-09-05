// Purpose: define the client-side, versioned safe surface of the report API.
// Boundary: this model deliberately excludes plans, prompts, checkpoints, and
// provider attempt artifacts that are not public report-reader data.

const htmlSinglePaperV2 = 'html_single_paper_v2';

enum ReportGenerationStatus { queued, running, retryable, succeeded, failed }

class ReportGenerationSubmission {
  const ReportGenerationSubmission({
    required this.jobId,
    required this.paperId,
    required this.pipelineVersion,
    required this.status,
  });

  final String jobId;
  final String paperId;
  final String pipelineVersion;
  final ReportGenerationStatus status;
}

class ReportGenerationState {
  const ReportGenerationState({
    required this.jobId,
    required this.paperId,
    required this.pipelineVersion,
    required this.status,
    required this.updatedAt,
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
  final ReportGenerationStatus status;
  final DateTime updatedAt;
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
    required this.markdownContent,
    required this.htmlContent,
    required this.renderedHtmlHash,
    required this.signal,
    required this.generatedAt,
  });

  final String reportId;
  final String paperId;
  final String pipelineVersion;
  final String markdownContent;
  final String htmlContent;
  final String renderedHtmlHash;
  final Map<String, Object?> signal;
  final DateTime generatedAt;
}

class ReportLibraryItem {
  const ReportLibraryItem({
    required this.reportId,
    required this.paperId,
    required this.status,
    required this.markdownContent,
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
  final String markdownContent;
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
