// Fake API pipeline laporan untuk pengujian; tidak dikompilasi ke paket produksi.

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_api.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_models.dart';

class FakeReportPipelineApi implements ReportPipelineApi, ReportLibraryApi {
  FakeReportPipelineApi({
    this.submitHandler,
    this.statusHandler,
    this.retryHandler,
    this.reportHandler,
    this.libraryHandler,
    this.facetsHandler,
    this.rateHandler,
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
  final Future<ApiResult<ReportFacets>> Function(ApiRequestMetadata metadata)?
  facetsHandler;
  final Future<ApiResult<int>> Function(
    String reportId,
    int rating,
    ApiRequestMetadata metadata,
  )?
  rateHandler;

  final List<String> submittedPaperIds = <String>[];
  final List<String> submittedPipelineVersions = <String>[];
  final List<String> polledJobIds = <String>[];
  final List<String> retriedJobIds = <String>[];
  final List<String> readReportIds = <String>[];
  final List<String?> listedCursors = <String?>[];
  final List<ReportLibraryQuery> listedQueries = <ReportLibraryQuery>[];
  final List<ApiRequestMetadata> facetRequests = <ApiRequestMetadata>[];
  final List<String> ratedReportIds = <String>[];
  final List<int> ratedScores = <int>[];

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
  Future<ApiResult<ReportFacets>> listFacets({
    required ApiRequestMetadata metadata,
  }) async {
    facetRequests.add(metadata);
    if (facetsHandler != null) return facetsHandler!(metadata);
    return ApiResult<ReportFacets>.success(
      const ReportFacets(
        categories: <String>[],
        formats: <ReportFacetFormat>[],
      ),
    );
  }

  @override
  Future<ApiResult<ReportLibraryPage>> listReports({
    required ApiRequestMetadata metadata,
    String? cursor,
    int pageSize = 25,
    ReportLibraryQuery query = const ReportLibraryQuery(),
  }) async {
    listedCursors.add(cursor);
    listedQueries.add(query);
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
  }) async {
    ratedReportIds.add(reportId);
    ratedScores.add(rating);
    if (rateHandler != null) return rateHandler!(reportId, rating, metadata);
    return ApiResult<int>.success(rating);
  }

  @override
  Future<ApiResult<void>> deleteReport({
    required String reportId,
    required ApiRequestMetadata metadata,
  }) async => ApiResult<void>.failure(ApiError.fromStatusCode(503));
}
