// Purpose: menyusun bacaan legacy/lokal yang ada dengan bacaan v2 Core Batch 6.
// Kegagalan v2 Core tidak pernah mengubah catatan legacy; kedua jalur hanya mengekspos permukaan ReaderReport bertipe ke view model.

import '../report_pipeline/report_pipeline_api.dart';
import 'reader_models.dart';
import 'remote_reader_loader.dart';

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
  Future<ReaderRemoteLoadResult> loadRemote(String reportId) {
    // Repositori lama yang mampu memuat remote dipakai agar rating yang sudah
    // tersimpan tetap terpasang pada report hasil muat ulang.
    final legacy = _legacyRepository;
    if (legacy is RemoteReaderRepository) {
      return (legacy as RemoteReaderRepository).loadRemote(reportId);
    }
    return loadRemoteReaderReport(
      api: _api,
      metadataFactory: _metadataFactory,
      reportId: reportId,
      assetBaseUri: assetBaseUri,
    );
  }
}
