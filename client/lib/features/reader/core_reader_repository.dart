// Purpose: memuat laporan yang telah dikomit dari Core untuk pembaca produksi dan mengekspos perilaku penilaian/hapus aman tanpa fallback fixture lokal.
// Penilaian memakai endpoint penilaian laporan kanonik; pembaca hanya menerima DTO ReportArtifactRead tervalidasi tanpa HTML mentah.

import 'dart:async';

import '../../core/api/api_models.dart';
import '../../core/api/core_api_client.dart';
import '../../core/api/request_ids.dart';
import '../report_pipeline/report_pipeline_api.dart';
import '../report_pipeline/report_pipeline_models.dart';
import 'reader_models.dart';
import 'reader_offline_store.dart';
import 'remote_reader_loader.dart';
import 'v2_report_presentation.dart';

class CoreReaderRepository implements ReaderRepository, RemoteReaderRepository {
  CoreReaderRepository({
    required ReportPipelineApi api,
    required CoreApiClient client,
    required ReportRequestMetadataFactory metadataFactory,
    this.assetBaseUri,
    this.cacheStore,
    this.accountId,
  }) : _api = api,
       _client = client,
       _metadataFactory = metadataFactory,
       _libraryApi = _resolveLibraryApi(api);

  final ReportPipelineApi _api;
  final ReportLibraryApi? _libraryApi;
  final CoreApiClient _client;
  final ReportRequestMetadataFactory _metadataFactory;
  final Uri? assetBaseUri;
  final ReaderCacheStore? cacheStore;
  final String? accountId;

  /// Mengembalikan akun cache yang valid atau null bila cache tidak dipakai.
  String? get _cacheAccountId {
    final id = accountId;
    return id == null || id.trim().isEmpty ? null : id;
  }

  /// Memakai permukaan API pipeline yang sama untuk endpoint rating laporan.
  static ReportLibraryApi? _resolveLibraryApi(ReportPipelineApi api) {
    if (api is ReportLibraryApi) return api as ReportLibraryApi;
    return null;
  }

  @override
  Future<ReaderReport?> loadCached(String reportId) async {
    final store = cacheStore;
    final account = _cacheAccountId;
    if (store == null || account == null) return null;
    final cached = await store.read(accountId: account, reportId: reportId);
    if (cached == null) return null;
    return V2ReportPresentation.fromArtifact(
      artifact: cached.toArtifact(),
      assetBaseUri: assetBaseUri,
    );
  }

  @override
  Future<ReaderRemoteLoadResult> loadRemote(String reportId) async {
    return loadRemoteReaderReport(
      api: _api,
      metadataFactory: _metadataFactory,
      reportId: reportId,
      assetBaseUri: assetBaseUri,
      onArtifactLoaded: _cacheArtifact,
    );
  }

  /// Menyimpan salinan artifact report terakhir untuk pemakaian offline.
  void _cacheArtifact(ReportArtifactRead artifact) {
    final store = cacheStore;
    final account = _cacheAccountId;
    if (store == null || account == null) return;
    final cached = CachedReaderReport.fromArtifact(
      artifact: artifact,
      savedAt: DateTime.now().toUtc(),
    );
    unawaited(
      store.write(
        accountId: account,
        reportId: artifact.reportId,
        report: cached,
      ),
    );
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
    if (!result.isSuccess) return ReaderDeleteOutcome.failure();
    final store = cacheStore;
    final account = _cacheAccountId;
    if (store != null && account != null) {
      unawaited(store.delete(accountId: account, reportId: reportId));
    }
    return ReaderDeleteOutcome.success();
  }
}
