// Bagian dari report_pipeline_api.dart: tiruan API pipeline laporan di memori.

part of 'report_pipeline_api.dart';

class FakeReportPipelineApi implements ReportPipelineApi, ReportLibraryApi {
  FakeReportPipelineApi({
    this.submitHandler,
    this.statusHandler,
    this.retryHandler,
    this.reportHandler,
    this.libraryHandler,
  });

  final Future<ApiResult<ReportGenerationSubmission>> Function(
    String paperId,
    ApiRequestMetadata metadata,
  )?
  submitHandler;
  final Future<ApiResult<ReportGenerationState>> Function(
    String jobId,
    ApiRequestMetadata metadata,
  )?
  statusHandler;
  final Future<ApiResult<ReportGenerationState>> Function(
    String jobId,
    ApiRequestMetadata metadata,
  )?
  retryHandler;
  final Future<ApiResult<ReportArtifactRead>> Function(
    String reportId,
    ApiRequestMetadata metadata,
  )?
  reportHandler;
  final Future<ApiResult<ReportLibraryPage>> Function(
    ApiRequestMetadata metadata,
    String? cursor,
    int pageSize,
  )?
  libraryHandler;

  final List<String> submittedPaperIds = <String>[];
  final List<String> submittedPipelineVersions = <String>[];
  final List<String> polledJobIds = <String>[];
  final List<String> retriedJobIds = <String>[];
  final List<String> readReportIds = <String>[];
  final List<String?> listedCursors = <String?>[];

  @override
  Future<ApiResult<ReportGenerationSubmission>> submit({
    required String paperId,
    required ApiRequestMetadata metadata,
    String? pipelineVersion,
  }) async {
    submittedPaperIds.add(paperId);
    submittedPipelineVersions.add(pipelineVersion ?? htmlSinglePaperV2);
    if (submitHandler != null) return submitHandler!(paperId, metadata);
    return ApiResult<ReportGenerationSubmission>.failure(
      ApiError.fromStatusCode(503),
    );
  }

  @override
  Future<ApiResult<ReportGenerationState>> getStatus({
    required String jobId,
    required ApiRequestMetadata metadata,
  }) async {
    polledJobIds.add(jobId);
    if (statusHandler != null) return statusHandler!(jobId, metadata);
    return ApiResult<ReportGenerationState>.failure(
      ApiError.fromStatusCode(503),
    );
  }

  @override
  Future<ApiResult<ReportGenerationState>> retry({
    required String jobId,
    required ApiRequestMetadata metadata,
  }) async {
    retriedJobIds.add(jobId);
    if (retryHandler != null) return retryHandler!(jobId, metadata);
    return ApiResult<ReportGenerationState>.failure(
      ApiError.fromStatusCode(503),
    );
  }

  @override
  Future<ApiResult<ReportArtifactRead>> getReport({
    required String reportId,
    required ApiRequestMetadata metadata,
  }) async {
    readReportIds.add(reportId);
    if (reportHandler != null) return reportHandler!(reportId, metadata);
    return ApiResult<ReportArtifactRead>.failure(ApiError.fromStatusCode(503));
  }

  @override
  Future<ApiResult<ReportLibraryPage>> listReports({
    required ApiRequestMetadata metadata,
    String? cursor,
    int pageSize = 25,
    ReportLibraryQuery query = const ReportLibraryQuery(),
  }) async {
    listedCursors.add(cursor);
    if (libraryHandler != null) {
      return libraryHandler!(metadata, cursor, pageSize);
    }
    return ApiResult<ReportLibraryPage>.failure(ApiError.fromStatusCode(503));
  }

  @override
  Future<ApiResult<int>> rateReport({
    required String reportId,
    required int rating,
    required ApiRequestMetadata metadata,
  }) async => ApiResult<int>.failure(ApiError.fromStatusCode(503));

  @override
  Future<ApiResult<void>> deleteReport({
    required String reportId,
    required ApiRequestMetadata metadata,
  }) async => ApiResult<void>.failure(ApiError.fromStatusCode(503));
}
