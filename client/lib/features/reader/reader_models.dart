// Purpose: define typed reader reports, evidence, figures, and repository outcomes.
// Boundary: Sprint 6 uses deterministic local fixtures; production persistence is out of scope.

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
    ReaderRelation.supports => 'mendukung',
    ReaderRelation.contradicts => 'menyanggah',
    ReaderRelation.context => 'konteks',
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
    required this.title,
    required this.authors,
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
  final String title;
  final String authors;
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
      title: title,
      authors: authors,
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
    final uriMatch = RegExp(r'arxiv\.org/(?:abs|pdf)/([0-9]+\.[0-9]+(?:v[0-9]+)?)').firstMatch(sourceUri);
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
    message: 'Rating tersimpan.',
  );

  factory ReaderRatingOutcome.conflict() => const ReaderRatingOutcome(
    state: ReaderRatingState.conflict,
    message: 'Rating bentrok dengan perubahan terbaru.',
  );

  factory ReaderRatingOutcome.failed() => const ReaderRatingOutcome(
    state: ReaderRatingState.failed,
    message: 'Rating belum dapat disimpan.',
  );
}

class ReaderDeleteOutcome {
  const ReaderDeleteOutcome({required this.succeeded, required this.message});

  final bool succeeded;
  final String message;

  factory ReaderDeleteOutcome.success() => const ReaderDeleteOutcome(
    succeeded: true,
    message: 'Report dihapus dari Library.',
  );

  factory ReaderDeleteOutcome.failure() => const ReaderDeleteOutcome(
    succeeded: false,
    message: 'Report belum dapat dihapus.',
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

enum ReaderRemoteLoadState { ready, notFound, failure }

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

typedef ReaderRatingHandler =
    Future<ReaderRatingOutcome> Function(String reportId, int rating);
typedef ReaderDeleteHandler =
    Future<ReaderDeleteOutcome> Function(String reportId);

class FakeReaderRepository implements ReaderRepository {
  FakeReaderRepository({
    List<ReaderReport>? reports,
    this.ratingHandler,
    this.deleteHandler,
  }) : reports = List<ReaderReport>.unmodifiable(
         reports ?? ReaderFixtures.reports(),
       );

  final List<ReaderReport> reports;
  final ReaderRatingHandler? ratingHandler;
  final ReaderDeleteHandler? deleteHandler;
  final List<String> deletedReportIds = <String>[];

  @override
  Future<ReaderReport?> loadCached(String reportId) async {
    for (final report in reports) {
      if (report.id == reportId) return report;
    }
    return null;
  }

  @override
  Future<ReaderRatingOutcome> rateReport({
    required String reportId,
    required int rating,
  }) async {
    if (ratingHandler != null) return ratingHandler!(reportId, rating);
    return ReaderRatingOutcome.saved();
  }

  @override
  Future<ReaderDeleteOutcome> deleteReport(String reportId) async {
    deletedReportIds.add(reportId);
    if (deleteHandler != null) return deleteHandler!(reportId);
    return ReaderDeleteOutcome.success();
  }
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
      lineHeight: lineHeight ?? this.lineHeight,
      contentWidth: contentWidth ?? this.contentWidth,
      highlights: highlights ?? this.highlights,
    );
  }
}

class ReaderFixtures {
  static const reportId = 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa';

  static List<ReaderReport> reports() => <ReaderReport>[
    ReaderReport(
      id: reportId,
      title: 'Reliable Retrieval for Small Research Teams',
      authors: 'A. Rahman, B. Lee',
      markdown: '''## Ringkasan

Sistem retrieval ini meningkatkan cakupan evidence untuk workflow riset.

### Metode

- Menggunakan retrieval berbasis evidence.
- Menjaga hubungan klaim dan sumber.

| Metrik | Nilai |
| --- | --- |
| Coverage | 0.91 |
| Precision | 0.88 |

```python
print("copy only")
```

![Arsitektur retrieval](figure-1)
''',
      sourceUri: 'https://arxiv.org/abs/2502.07071',
      pdfUri: 'https://arxiv.org/pdf/2502.07071',
      evidence: <ReaderEvidence>[
        ReaderEvidence(
          id: 'evidence-001',
          sourceId: 'arxiv:2502.07071v3',
          quote: 'Evidence coverage is measured over retrieved claims.',
          relation: ReaderRelation.supports,
        ),
        ReaderEvidence(
          id: 'evidence-missing',
          sourceId: 'private://expired/source-span',
          quote: '',
          relation: ReaderRelation.context,
          available: false,
        ),
      ],
      figures: <ReaderFigure>[
        ReaderFigure(
          id: 'figure-1',
          caption: 'Arsitektur retrieval dan evidence mapping.',
        ),
        ReaderFigure(
          id: 'figure-missing',
          caption: 'Figure yang belum tersedia.',
          available: false,
        ),
      ],
      rating: 9,
    ),
  ];
}
