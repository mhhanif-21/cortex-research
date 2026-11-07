// Helper kanonik pemuatan report remote reader agar tidak disalin antar repositori.
// Boundary: hanya DTO report tervalidasi yang diubah menjadi presentasi reader aman.

import '../../core/api/api_models.dart';
import '../../core/api/reader_asset_loader.dart';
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
  ReaderAssetLoader? assetLoader,
  Future<void> Function(ReportArtifactRead artifact)? onArtifactLoaded,
  bool Function()? isActive,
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
    if (error?.kind == ApiErrorKind.unauthorized ||
        error?.kind == ApiErrorKind.forbidden) {
      return ReaderRemoteLoadResult(
        state: ReaderRemoteLoadState.denied,
        message: error!.message,
      );
    }
    // Hanya kegagalan transport, bukan respons 5xx, mengizinkan cache offline.
    if (error?.kind == ApiErrorKind.offline) {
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
  if (isActive?.call() == false) {
    return const ReaderRemoteLoadResult(
      state: ReaderRemoteLoadState.denied,
      message: 'Account session changed.',
    );
  }
  final ReaderReport report;
  try {
    report = V2ReportPresentation.fromArtifact(
      artifact: result.value!,
      assetBaseUri: assetBaseUri,
      assetLoader: assetLoader,
    );
  } on FormatException {
    return const ReaderRemoteLoadResult(
      state: ReaderRemoteLoadState.failure,
      message: 'The report content could not be read. Please try again.',
    );
  }
  await onArtifactLoaded?.call(result.value!);
  return ReaderRemoteLoadResult(
    state: ReaderRemoteLoadState.ready,
    report: report,
    message: 'Report loaded from Core API.',
  );
}
