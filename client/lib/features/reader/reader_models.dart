// Purpose: mendefinisikan laporan pembaca bertipe, bukti, figur, dan hasil repositori.
// Sprint 6 memakai fixture lokal deterministik; persistensi produksi berada di luar lingkup.

enum ReaderSyncState { loading, ready, offline, notFound, failure, deleted }

enum ReaderRelation { supports, contradicts, context }

class ReaderEvidence {
  const ReaderEvidence({
    required this.id,
    required this.sourceId,
    required this.quote,
    required this.relation,
    this.available = true,
  });

  final String id;
  final String sourceId;
  final String quote;
  final ReaderRelation relation;
  final bool available;

  String get relationLabel => switch (relation) {
    ReaderRelation.supports => 'supports',
    ReaderRelation.contradicts => 'contradicts',
    ReaderRelation.context => 'context',
  };
}

class ReaderFigure {
  const ReaderFigure({
    required this.id,
    required this.caption,
    this.available = true,
    this.assetPath,
    this.tableRows = const <List<String>>[],
  });

  final String id;
  final String caption;
  final bool available;
  final String? assetPath;
  final List<List<String>> tableRows;
}

class ReaderReport {
  const ReaderReport({
    required this.id,
    this.paperId = '',
    required this.title,
    required this.authors,
    this.formatLabel = '',
    required this.markdown,
    required this.sourceUri,
    required this.pdfUri,
    this.evidence = const <ReaderEvidence>[],
    this.figures = const <ReaderFigure>[],
    this.rating,
    this.pipelineVersion = 'legacy',
    this.htmlContent,
    this.renderedHtmlHash,
    this.signal = const <String, Object?>{},
    this.assetBaseUri,
    this.assetRequestHeaders = const <String, String>{},
    this.offlineMathAvailable = false,
  });

  final String id;
  final String paperId;
  final String title;
  final String authors;
  final String formatLabel;
  final String markdown;
  final String sourceUri;
  final String pdfUri;
  final List<ReaderEvidence> evidence;
  final List<ReaderFigure> figures;
  final int? rating;
  final String pipelineVersion;
  final String? htmlContent;
  final String? renderedHtmlHash;
  final Map<String, Object?> signal;
  final Uri? assetBaseUri;
  final Map<String, String> assetRequestHeaders;
  final bool offlineMathAvailable;

  ReaderReport copyWith({int? rating}) {
    return ReaderReport(
      id: id,
      paperId: paperId,
      title: title,
      authors: authors,
      formatLabel: formatLabel,
      markdown: markdown,
      sourceUri: sourceUri,
      pdfUri: pdfUri,
      evidence: evidence,
      figures: figures,
      rating: rating ?? this.rating,
      pipelineVersion: pipelineVersion,
      htmlContent: htmlContent,
      renderedHtmlHash: renderedHtmlHash,
      signal: signal,
      assetBaseUri: assetBaseUri,
      assetRequestHeaders: assetRequestHeaders,
      offlineMathAvailable: offlineMathAvailable,
    );
  }

  String get displayCategory {
    final cat = signal['category'];
    if (cat is String && cat.isNotEmpty) return cat;
    return 'Machine Learning';
  }

  String get displayArxivId {
    final uriMatch = RegExp(
      r'arxiv\.org/(?:abs|pdf)/([0-9]+\.[0-9]+(?:v[0-9]+)?)',
    ).firstMatch(sourceUri);
    if (uriMatch != null) return uriMatch.group(1)!;
    if (id.length > 8) return id.substring(0, 8);
    return id;
  }
}

enum ReaderRatingState { saved, conflict, failed }

class ReaderRatingOutcome {
  const ReaderRatingOutcome({required this.state, required this.message});

  final ReaderRatingState state;
  final String message;

  factory ReaderRatingOutcome.saved() => const ReaderRatingOutcome(
    state: ReaderRatingState.saved,
    message: 'Rating saved.',
  );

  factory ReaderRatingOutcome.conflict() => const ReaderRatingOutcome(
    state: ReaderRatingState.conflict,
    message: 'Rating conflicts with a newer change.',
  );

  factory ReaderRatingOutcome.failed() => const ReaderRatingOutcome(
    state: ReaderRatingState.failed,
    message: 'Rating could not be saved.',
  );
}

class ReaderDeleteOutcome {
  const ReaderDeleteOutcome({required this.succeeded, required this.message});

  final bool succeeded;
  final String message;

  factory ReaderDeleteOutcome.success() => const ReaderDeleteOutcome(
    succeeded: true,
    message: 'Report removed from Library.',
  );

  factory ReaderDeleteOutcome.failure() => const ReaderDeleteOutcome(
    succeeded: false,
    message: 'Report could not be deleted.',
  );
}

abstract interface class ReaderRepository {
  Future<ReaderReport?> loadCached(String reportId);

  Future<ReaderRatingOutcome> rateReport({
    required String reportId,
    required int rating,
  });

  Future<ReaderDeleteOutcome> deleteReport(String reportId);
}

enum ReaderRemoteLoadState { ready, notFound, offline, failure }

class ReaderRemoteLoadResult {
  const ReaderRemoteLoadResult({
    required this.state,
    this.report,
    required this.message,
  });

  final ReaderRemoteLoadState state;
  final ReaderReport? report;
  final String message;
}

abstract interface class RemoteReaderRepository {
  Future<ReaderRemoteLoadResult> loadRemote(String reportId);
}

enum ReaderLineHeight {
  compact(1.45, 'Ringkas'),
  comfortable(1.65, 'Nyaman'),
  spacious(1.85, 'Lapang');

  const ReaderLineHeight(this.value, this.label);
  final double value;
  final String label;
}

enum ReaderContentWidth {
  narrow(34.0, 'Sempit'),
  standard(24.0, 'Standar'),
  wide(16.0, 'Lebar');

  const ReaderContentWidth(this.horizontalPadding, this.label);
  final double horizontalPadding;
  final String label;
}

enum ReaderTheme { light, dark, sepia, malam }

class ReaderViewState {
  const ReaderViewState({
    this.report,
    this.syncState = ReaderSyncState.loading,
    this.message = '',
    this.expandedEvidenceId,
    this.theme = ReaderTheme.light,
    this.fontScale = 1.0,
    this.fontFamily = 'System',
    this.lineHeight = ReaderLineHeight.comfortable,
    this.contentWidth = ReaderContentWidth.standard,
    this.highlights = const <String>{},
  });

  final ReaderReport? report;
  final ReaderSyncState syncState;
  final String message;
  final String? expandedEvidenceId;
  final ReaderTheme theme;
  final double fontScale;
  final String fontFamily;
  final ReaderLineHeight lineHeight;
  final ReaderContentWidth contentWidth;
  final Set<String> highlights;

  ReaderViewState copyWith({
    ReaderReport? report,
    ReaderSyncState? syncState,
    String? message,
    String? expandedEvidenceId,
    ReaderTheme? theme,
    double? fontScale,
    String? fontFamily,
    ReaderLineHeight? lineHeight,
    ReaderContentWidth? contentWidth,
    Set<String>? highlights,
    bool clearReport = false,
    bool clearExpandedEvidence = false,
  }) {
    return ReaderViewState(
      report: clearReport ? null : (report ?? this.report),
      syncState: syncState ?? this.syncState,
      message: message ?? this.message,
      expandedEvidenceId: clearExpandedEvidence
          ? null
          : (expandedEvidenceId ?? this.expandedEvidenceId),
      theme: theme ?? this.theme,
      fontScale: fontScale ?? this.fontScale,
      fontFamily: fontFamily ?? this.fontFamily,
      lineHeight: lineHeight ?? this.lineHeight,
      contentWidth: contentWidth ?? this.contentWidth,
      highlights: highlights ?? this.highlights,
    );
  }
}
