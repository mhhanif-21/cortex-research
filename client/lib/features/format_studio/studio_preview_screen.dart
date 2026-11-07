/// Pembacaan contoh tanpa mutasi memakai mesin Reader existing.
library;

import 'package:flutter/material.dart';
import '../../core/api/api_models.dart';
import '../../core/api/reader_asset_loader.dart';
import '../reader/reader_models.dart';
import '../reader/reader_preferences.dart';
import '../reader/reader_screen.dart';
import '../reader/reader_view_model.dart';
import '../report_formats/report_document_adapter.dart';
import 'studio_repository.dart';

/// Membuka preview nyata tanpa cache laporan, rating atau penghapusan.
class StudioPreviewScreen extends StatefulWidget {
  /// Mengikat pembaca pada room dan run yang dipilih pengguna.
  const StudioPreviewScreen({
    super.key,
    required this.repository,
    required this.roomId,
    required this.runId,
    required this.formatName,
    this.assetLoader,
    this.assetBaseUri,
    this.preferences,
    this.externalLinkOpener = const NoopExternalLinkOpener(),
  });
  final StudioRepository repository;
  final String roomId;
  final String runId;
  final String formatName;
  final Uri? assetBaseUri;
  final ReaderAssetLoader? assetLoader;
  final ReaderPreferencesStore? preferences;
  final ExternalLinkOpener externalLinkOpener;

  @override
  State<StudioPreviewScreen> createState() => _StudioPreviewScreenState();
}

class _StudioPreviewScreenState extends State<StudioPreviewScreen> {
  late final ReaderViewModel _model;

  @override
  void initState() {
    super.initState();
    _model = ReaderViewModel(
      repository: _PreviewRepository(widget),
      reportId: widget.runId,
      preferencesStore: widget.preferences,
    );
  }

  @override
  void dispose() {
    _model.dispose();
    widget.assetLoader?.close();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => ReaderScreen(
    viewModel: _model,
    previewMode: true,
    externalLinkOpener: widget.externalLinkOpener,
  );
}

/// Mengadaptasi pemuatan preview ke state Reader tanpa akses cache Library.
class _PreviewRepository implements ReaderRepository, RemoteReaderRepository {
  _PreviewRepository(this.screen);
  final StudioPreviewScreen screen;

  @override
  Future<ReaderReport?> loadCached(String reportId) async => null;

  @override
  Future<ReaderRemoteLoadResult> loadRemote(String reportId) async {
    final result = await screen.repository.preview(screen.roomId, screen.runId);
    if (!result.isSuccess) {
      return ReaderRemoteLoadResult(
        state: switch (result.error!.kind) {
          ApiErrorKind.notFound => ReaderRemoteLoadState.notFound,
          ApiErrorKind.unauthorized ||
          ApiErrorKind.forbidden => ReaderRemoteLoadState.denied,
          ApiErrorKind.offline => ReaderRemoteLoadState.offline,
          _ => ReaderRemoteLoadState.failure,
        },
        message:
            'The example could not be loaded. Return to the conversation and try again.',
      );
    }
    try {
      return ReaderRemoteLoadResult(
        state: ReaderRemoteLoadState.ready,
        message: '',
        report: reportDocumentToReader(
          result.value!,
          resourceId: screen.runId,
          previewRoomId: screen.roomId,
          formatName: screen.formatName,
          assetBaseUri: screen.assetBaseUri,
          assetLoader: screen.assetLoader,
        ),
      );
    } on FormatException {
      return const ReaderRemoteLoadResult(
        state: ReaderRemoteLoadState.failure,
        message: 'This example could not be displayed. Please try again.',
      );
    }
  }

  @override
  Future<ReaderRatingOutcome> rateReport({
    required String reportId,
    required int rating,
  }) => Future.error(UnsupportedError('Preview documents cannot be rated'));

  @override
  Future<ReaderDeleteOutcome> deleteReport(String reportId) =>
      Future.error(UnsupportedError('Preview documents cannot delete reports'));
}
