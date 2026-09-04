// Purpose: load committed reports from Core for the production reader and
// expose safe delete behavior without a local fixture fallback.
// Boundary: the reader receives only the validated ReportArtifactRead DTO;
// raw HTML is parsed by the existing safe presentation pipeline, never mounted
// in a WebView.

import '../../core/api/api_models.dart';
import '../../core/api/core_api_client.dart';
import '../../core/api/request_ids.dart';
import '../report_pipeline/report_pipeline_api.dart';
import 'reader_models.dart';
import 'v2_report_presentation.dart';

class CoreReaderRepository implements ReaderRepository, RemoteReaderRepository {
  CoreReaderRepository({
    required ReportPipelineApi api,
    required CoreApiClient client,
    required ReportRequestMetadataFactory metadataFactory,
    this.assetBaseUri,
  }) : _api = api,
       _client = client,
       _metadataFactory = metadataFactory;

  final ReportPipelineApi _api;
  final CoreApiClient _client;
  final ReportRequestMetadataFactory _metadataFactory;
  final Uri? assetBaseUri;

  @override
  Future<ReaderReport?> loadCached(String reportId) async => null;

  @override
  Future<ReaderRemoteLoadResult> loadRemote(String reportId) async {
    final metadata = _metadataFactory();
    final result = await _api.getReport(reportId: reportId, metadata: metadata);
    if (!result.isSuccess || result.value == null) {
      final error = result.error;
      if (error?.kind == ApiErrorKind.notFound) {
        return const ReaderRemoteLoadResult(
          state: ReaderRemoteLoadState.notFound,
          message: 'Report tidak tersedia dalam ruang kerja ini.',
        );
      }
      return ReaderRemoteLoadResult(
        state: ReaderRemoteLoadState.failure,
        message: error?.message ?? 'Report belum dapat dimuat dari Core API.',
      );
    }
    return ReaderRemoteLoadResult(
      state: ReaderRemoteLoadState.ready,
      report: V2ReportPresentation.fromArtifact(
        artifact: result.value!,
        assetBaseUri: assetBaseUri,
        assetRequestHeaders: _assetRequestHeaders(metadata),
      ),
      message: 'Report v2 dimuat dari Core API.',
    );
  }

  @override
  Future<ReaderRatingOutcome> rateReport({
    required String reportId,
    required int rating,
  }) async {
    return ReaderRatingOutcome.failed();
  }

  @override
  Future<ReaderDeleteOutcome> deleteReport(String reportId) async {
    final result = await _client.send<Object?>(
      ApiCommand<Object?>(
        method: 'DELETE',
        path: '/v1/reports/$reportId',
        metadata: _metadataFactory(
          idempotencyKey: newIdempotencyKey('delete-report'),
        ),
      ),
    );
    return result.isSuccess
        ? ReaderDeleteOutcome.success()
        : ReaderDeleteOutcome.failure();
  }

  Map<String, String> _assetRequestHeaders(ApiRequestMetadata metadata) {
    final headers = <String, String>{
      'X-Correlation-Id': metadata.correlationId,
    };
    final authorization = metadata.toHeaders()['Authorization'];
    if (authorization != null && authorization.isNotEmpty) {
      headers['Authorization'] = authorization;
    }
    return headers;
  }
}
