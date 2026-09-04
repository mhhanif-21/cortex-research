// Purpose: compose existing legacy/local reads with the Batch 6 v2 Core read.
// Boundary: a v2 Core miss never alters legacy records; both paths expose only
// the typed ReaderReport surface to the view model.

import '../../core/api/api_models.dart';
import '../report_pipeline/report_pipeline_api.dart';
import 'reader_models.dart';
import 'v2_report_presentation.dart';

class CoreV2ReaderRepository
    implements ReaderRepository, RemoteReaderRepository {
  CoreV2ReaderRepository({
    required ReaderRepository legacyRepository,
    required ReportPipelineApi api,
    required ReportRequestMetadataFactory metadataFactory,
    this.assetBaseUri,
  }) : _legacyRepository = legacyRepository,
       _api = api,
       _metadataFactory = metadataFactory;

  final ReaderRepository _legacyRepository;
  final ReportPipelineApi _api;
  final ReportRequestMetadataFactory _metadataFactory;
  final Uri? assetBaseUri;

  @override
  Future<ReaderReport?> loadCached(String reportId) =>
      _legacyRepository.loadCached(reportId);

  @override
  Future<ReaderRatingOutcome> rateReport({
    required String reportId,
    required int rating,
  }) => _legacyRepository.rateReport(reportId: reportId, rating: rating);

  @override
  Future<ReaderDeleteOutcome> deleteReport(String reportId) =>
      _legacyRepository.deleteReport(reportId);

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
