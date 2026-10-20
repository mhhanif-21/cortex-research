// Helper kanonik pemuatan report remote reader agar tidak disalin antar repositori.
// Boundary: hanya DTO report tervalidasi yang diubah menjadi presentasi reader aman.

import '../../core/api/api_models.dart';
import '../report_pipeline/report_pipeline_api.dart';
import '../report_pipeline/report_pipeline_models.dart';
import 'reader_models.dart';
import 'v2_report_presentation.dart';

/// Memuat report v2 dari Core dan memetakan hasilnya ke hasil reader remote.
Future<ReaderRemoteLoadResult> loadRemoteReaderReport({
  required ReportPipelineApi api,
  required ReportRequestMetadataFactory metadataFactory,
  required String reportId,
  Uri? assetBaseUri,
  void Function(ReportArtifactRead artifact)? onArtifactLoaded,
}) async {
  final metadata = metadataFactory();
  final result = await api.getReport(reportId: reportId, metadata: metadata);
  if (!result.isSuccess || result.value == null) {
    final error = result.error;
    if (error?.kind == ApiErrorKind.notFound) {
      return const ReaderRemoteLoadResult(
        state: ReaderRemoteLoadState.notFound,
        message: 'Report is not available in this workspace.',
      );
    }
    // Transport 503 menandakan perangkat sedang offline, bukan kegagalan data.
    if (error?.statusCode == 503) {
      return const ReaderRemoteLoadResult(
        state: ReaderRemoteLoadState.offline,
        message:
            'You are offline. This report is not saved on this device yet.',
      );
    }
    return ReaderRemoteLoadResult(
      state: ReaderRemoteLoadState.failure,
      message: error?.message ?? 'Report could not be loaded from Core API.',
    );
  }
  onArtifactLoaded?.call(result.value!);
  return ReaderRemoteLoadResult(
    state: ReaderRemoteLoadState.ready,
    report: V2ReportPresentation.fromArtifact(
      artifact: result.value!,
      assetBaseUri: assetBaseUri,
      assetRequestHeaders: readerAssetRequestHeaders(metadata),
    ),
    message: 'Report loaded from Core API.',
  );
}

/// Menyusun header permintaan aset reader dari metadata autentikasi.
Map<String, String> readerAssetRequestHeaders(ApiRequestMetadata metadata) {
  final headers = <String, String>{'X-Correlation-Id': metadata.correlationId};
  final authorization = metadata.toHeaders()['Authorization'];
  if (authorization != null && authorization.isNotEmpty) {
    headers['Authorization'] = authorization;
  }
  return headers;
}
