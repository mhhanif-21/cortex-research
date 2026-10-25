// Purpose: memuat laporan yang telah dikomit dari Core untuk pembaca produksi dan mengekspos perilaku penilaian/hapus aman tanpa fallback fixture lokal.
// Penilaian memakai endpoint penilaian laporan kanonik; pembaca hanya menerima DTO ReportArtifactRead tervalidasi tanpa HTML mentah.

import '../../core/api/api_models.dart';
import '../../core/api/reader_asset_loader.dart';
import '../../core/api/core_api_client.dart';
import '../../core/api/request_ids.dart';
import '../report_pipeline/report_pipeline_api.dart';
import '../report_pipeline/report_pipeline_models.dart';
import 'reader_models.dart';
import 'report_cache_invalidator.dart';
import 'reader_offline_store.dart';
import 'remote_reader_loader.dart';
import 'v2_report_presentation.dart';

class CoreReaderRepository implements ReaderRepository, RemoteReaderRepository {
  CoreReaderRepository({
    required ReportPipelineApi api,
    required CoreApiClient client,
    required ReportRequestMetadataFactory metadataFactory,
    this.assetBaseUri,
    this.assetLoader,
    this.cacheStore,
    this.accountId,
    this.cacheInvalidator,
    bool Function()? isActive,
  }) : _api = api,
       _client = client,
       _metadataFactory = metadataFactory,
       _isActive = isActive ?? (() => true),
       _libraryApi = _resolveLibraryApi(api);

  final ReportPipelineApi _api;
  final ReportLibraryApi? _libraryApi;
  final CoreApiClient _client;
  final ReportRequestMetadataFactory _metadataFactory;
  final Uri? assetBaseUri;
  final ReaderAssetLoader? assetLoader;
  final ReaderCacheStore? cacheStore;
  final String? accountId;
  final ReportCacheInvalidator? cacheInvalidator;
  final bool Function() _isActive;

  /// Menolak operasi dari scope lama dan report yang telah diinvalidasi.
  bool _allows(String reportId) =>
      _isActive() && (cacheInvalidator?.allows(reportId) ?? true);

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
    if (store == null || account == null || !_allows(reportId)) return null;
    final cached = await store.read(accountId: account, reportId: reportId);
    if (cached == null || !_allows(reportId)) return null;
    return V2ReportPresentation.fromArtifact(
      artifact: cached.toArtifact(),
      assetBaseUri: assetBaseUri,
      assetLoader: assetLoader,
    );
  }

  @override
  Future<ReaderRemoteLoadResult> loadRemote(String reportId) async {
    if (!_allows(reportId)) {
      return const ReaderRemoteLoadResult(
        state: ReaderRemoteLoadState.notFound,
        message: 'Report is no longer available.',
      );
    }
    final result = await loadRemoteReaderReport(
      api: _api,
      metadataFactory: _metadataFactory,
      reportId: reportId,
      assetBaseUri: assetBaseUri,
      assetLoader: assetLoader,
      onArtifactLoaded: _cacheArtifact,
      isActive: () => _allows(reportId),
    );
    if (!_allows(reportId)) {
      return const ReaderRemoteLoadResult(
        state: ReaderRemoteLoadState.notFound,
        message: 'Report is no longer available.',
      );
    }
    if (result.state == ReaderRemoteLoadState.notFound ||
        result.state == ReaderRemoteLoadState.denied) {
      await _invalidate(reportId);
    }
    return result;
  }

  /// Menyimpan salinan artifact report terakhir untuk pemakaian offline.
  Future<void> _cacheArtifact(ReportArtifactRead artifact) async {
    final store = cacheStore;
    final account = _cacheAccountId;
    if (store == null || account == null || !_allows(artifact.reportId)) return;
    final cached = CachedReaderReport.fromArtifact(
      artifact: artifact,
      savedAt: DateTime.now().toUtc(),
    );
    try {
      await store.write(
        accountId: account,
        reportId: artifact.reportId,
        report: cached,
      );
      if (!_allows(artifact.reportId)) {
        await store.delete(accountId: account, reportId: artifact.reportId);
      }
    } on Object {
      // Cache bersifat opsional; kegagalan perangkat tidak membatalkan report remote.
    }
  }

  /// Memakai invalidator yang sama dengan Library dan menahan galat perangkat.
  Future<void> _invalidate(String reportId) async {
    try {
      if (cacheInvalidator != null) {
        await cacheInvalidator!.invalidate(reportId);
      } else if (cacheStore != null && accountId != null) {
        await cacheStore!.delete(accountId: accountId!, reportId: reportId);
      }
    } on Object {
      // Penolakan akses tetap berlaku meskipun cache tidak dapat dihapus.
    }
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
    await _invalidate(reportId);
    return ReaderDeleteOutcome.success();
  }
}
