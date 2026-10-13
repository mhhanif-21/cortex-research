// Purpose: memuat laporan yang telah dikomit dari Core untuk pembaca produksi dan mengekspos perilaku penilaian/hapus aman tanpa fallback fixture lokal.
// Penilaian memakai endpoint penilaian laporan kanonik; pembaca hanya menerima DTO ReportArtifactRead tervalidasi tanpa HTML mentah.

import '../../core/api/api_models.dart';
import '../../core/api/core_api_client.dart';
import '../../core/api/request_ids.dart';
import '../report_pipeline/report_pipeline_api.dart';
import 'reader_models.dart';
import 'remote_reader_loader.dart';

class CoreReaderRepository implements ReaderRepository, RemoteReaderRepository {
  CoreReaderRepository({
    required ReportPipelineApi api,
    required CoreApiClient client,
    required ReportRequestMetadataFactory metadataFactory,
    this.assetBaseUri,
  }) : _api = api,
       _client = client,
       _metadataFactory = metadataFactory,
       _libraryApi = _resolveLibraryApi(api);

  final ReportPipelineApi _api;
  final ReportLibraryApi? _libraryApi;
  final CoreApiClient _client;
  final ReportRequestMetadataFactory _metadataFactory;
  final Uri? assetBaseUri;

  /// Memakai permukaan API pipeline yang sama untuk endpoint rating laporan.
  static ReportLibraryApi? _resolveLibraryApi(ReportPipelineApi api) {
    if (api is ReportLibraryApi) return api as ReportLibraryApi;
    return null;
  }

  @override
  Future<ReaderReport?> loadCached(String reportId) async => null;

  @override
  Future<ReaderRemoteLoadResult> loadRemote(String reportId) async {
    final result = await loadRemoteReaderReport(
      api: _api,
      metadataFactory: _metadataFactory,
      reportId: reportId,
      assetBaseUri: assetBaseUri,
    );
    return result;
  }

  @override
  Future<ReaderRatingOutcome> rateReport({
    required String reportId,
    required int rating,
  }) async {
    final libraryApi = _libraryApi;
    if (libraryApi == null) return ReaderRatingOutcome.failed();
    final result = await libraryApi.rateReport(
      reportId: reportId,
      rating: rating,
      metadata: _metadataFactory(),
    );
    if (!result.isSuccess) {
      return result.error?.statusCode == 409
          ? ReaderRatingOutcome.conflict()
          : ReaderRatingOutcome.failed();
    }
    return ReaderRatingOutcome.saved();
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
}
