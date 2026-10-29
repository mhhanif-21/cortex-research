// Purpose: verify S6-T07 safe Markdown rendering, reader states, evidence, and actions.

import 'package:flutter_test/flutter_test.dart';
import 'package:flutter/material.dart';

import 'package:cortex_research_client/app.dart';
import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/navigation/app_routes.dart';
import 'package:cortex_research_client/features/reader/core_reader_repository.dart';
import 'package:cortex_research_client/features/reader/reader_models.dart';
import 'support/fake_core_api_client.dart';
import 'support/fake_report_pipeline_api.dart';
import 'support/fake_repositories.dart';
import 'support/fixtures.dart';
import 'package:cortex_research_client/features/reader/reader_screen.dart';
import 'package:cortex_research_client/features/reader/reader_view_model.dart';
import 'package:cortex_research_client/features/reader/safe_markdown.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_api.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_models.dart';

void main() {
  final report = ReaderFixtures.reports().first;

  test('safe Markdown parser blocks HTML, script, and unsafe URI schemes', () {
    final nodes = SafeMarkdownParser.parse('''
<script>alert('x')</script>
[Unsafe](javascript:blocked)
[Local](file:///tmp/report.md)
[Safe](https://arxiv.org/abs/2502.07071)
''');

    expect(
      nodes.where((node) => node.type == SafeMarkdownNodeType.notice),
      hasLength(1),
    );
    expect(
      nodes.where(
        (node) => node.type == SafeMarkdownNodeType.link && !node.safe,
      ),
      hasLength(2),
    );
    final safeLink = nodes.last;
    expect(safeLink.type, SafeMarkdownNodeType.link);
    expect(safeLink.safe, isTrue);
    expect(SafeUriPolicy.isAllowed('http://arxiv.org/abs/1'), isFalse);
    expect(SafeUriPolicy.isAllowed('https://arxiv.org/abs/1'), isTrue);
  });

  test(
    'reader view model loads cache, validates rating, and deletes safely',
    () async {
      final repository = FakeReaderRepository(reports: <ReaderReport>[report]);
      final viewModel = ReaderViewModel(
        repository: repository,
        reportId: report.id,
      );

      await viewModel.load();
      expect(viewModel.state.syncState, ReaderSyncState.ready);
      expect(viewModel.state.report?.id, report.id);

      await viewModel.rateReport(11);
      expect(viewModel.state.message, contains('between 1 and 10'));
      await viewModel.rateReport(8);
      expect(viewModel.state.report?.rating, 8);

      await viewModel.deleteReport();
      expect(viewModel.state.syncState, ReaderSyncState.deleted);
      expect(repository.deletedReportIds, <String>[report.id]);
      viewModel.dispose();
    },
  );

  test(
    'rating uses the canonical JSON body endpoint shared with Library',
    () async {
      const reportId = '33333333-3333-3333-3333-333333333333';
      final client = FakeCoreApiClient();
      client.respondWith<Object?>(
        '/v1/reports/$reportId/rating',
        ApiResult<Object?>.success(<String, Object?>{
          'report_id': reportId,
          'score': 7,
        }),
      );
      final api = CoreReportPipelineApi(client: client);

      final result = await api.rateReport(
        reportId: reportId,
        rating: 7,
        metadata: const ApiRequestMetadata(correlationId: 'corr-rating'),
      );

      expect(result.isSuccess, isTrue);
      expect(result.value, 7);
      expect(client.requests.single.body, <String, Object?>{'score': 7});
    },
  );

  test(
    'core reader rating is restored from the report read after repository reload',
    () async {
      const reportId = '33333333-3333-3333-3333-333333333333';
      final artifact = ReportArtifactRead(
        reportId: reportId,
        paperId: '11111111-1111-1111-1111-111111111111',
        pipelineVersion: htmlSinglePaperV2,
        markdownContent: '# Judul laporan\n\nIsi ringkas.',
        generatedAt: DateTime.utc(2026, 8, 31),
      );
      int? persistedRating;
      final api = FakeReportPipelineApi(
        reportHandler: (id, metadata) async =>
            ApiResult<ReportArtifactRead>.success(
              ReportArtifactRead(
                reportId: artifact.reportId,
                paperId: artifact.paperId,
                pipelineVersion: artifact.pipelineVersion,
                markdownContent: artifact.markdownContent,
                generatedAt: artifact.generatedAt,
                rating: persistedRating,
              ),
            ),
        rateHandler: (id, rating, metadata) async {
          persistedRating = rating;
          return ApiResult<int>.success(rating);
        },
      );
      final repository = CoreReaderRepository(
        api: api,
        client: FakeCoreApiClient(),
        metadataFactory: ({String? idempotencyKey}) => ApiRequestMetadata(
          correlationId: 'corr-reader',
          idempotencyKey: idempotencyKey,
        ),
      );

      final first = ReaderViewModel(repository: repository, reportId: reportId);
      await first.load();
      expect(first.state.report?.rating, isNull);

      await first.rateReport(9);
      expect(first.state.report?.rating, 9);
      expect(api.ratedScores, <int>[9]);
      first.dispose();

      final reloaded = ReaderViewModel(
        repository: CoreReaderRepository(
          api: api,
          client: FakeCoreApiClient(),
          metadataFactory: ({String? idempotencyKey}) => ApiRequestMetadata(
            correlationId: 'corr-reader-reload',
            idempotencyKey: idempotencyKey,
          ),
        ),
        reportId: reportId,
      );
      await reloaded.load();
      expect(reloaded.state.report?.rating, 9);
      reloaded.dispose();
    },
  );

  testWidgets('reader renders table, figure fallback, and evidence quote', (
    tester,
  ) async {
    final viewModel = ReaderViewModel(
      repository: FakeReaderRepository(reports: <ReaderReport>[report]),
      reportId: report.id,
    );
    await tester.pumpWidget(
      MaterialApp(home: ReaderScreen(viewModel: viewModel)),
    );
    await tester.pumpAndSettle();

    await tester.drag(
      find.byKey(const ValueKey('reader-scroll')),
      const Offset(0, -240),
    );
    await tester.pump();
    expect(find.byKey(const ValueKey('reader-table-5')), findsOneWidget);
    await tester.drag(
      find.byKey(const ValueKey('reader-scroll')),
      const Offset(0, -900),
    );
    await tester.pump();
    expect(
      find.text('Figure unavailable: Figure yang belum tersedia.'),
      findsOneWidget,
    );
    expect(
      find.byKey(const ValueKey('reader-evidence-evidence-001')),
      findsOneWidget,
    );

    await tester.tap(
      find.byKey(const ValueKey('reader-evidence-evidence-001')),
    );
    await tester.pump();
    expect(
      find.textContaining('Evidence coverage is measured'),
      findsOneWidget,
    );
    viewModel.dispose();
  });

  testWidgets('reader hides pipeline metadata and can request another format', (
    tester,
  ) async {
    const paperId = '11111111-1111-1111-1111-111111111111';
    final report = ReaderReport(
      id: '33333333-3333-3333-3333-333333333333',
      paperId: paperId,
      title: 'Readable report',
      authors: 'Research team',
      markdown: '# Readable report\n\nA clear report body.',
      sourceUri: '',
      pdfUri: '',
      pipelineVersion: proseSummaryV1,
      signal: const <String, Object?>{'provider_debug': 'must not be visible'},
    );
    final viewModel = ReaderViewModel(
      repository: FakeReaderRepository(reports: <ReaderReport>[report]),
      reportId: report.id,
    );
    final generated = <String>[];
    await tester.pumpWidget(
      MaterialApp(
        home: ReaderScreen(
          viewModel: viewModel,
          reportFormatsApi: _ReaderFormatsApi(),
          reportMetadataFactory: ({String? idempotencyKey}) =>
              const ApiRequestMetadata(correlationId: 'corr-reader-formats'),
          onGenerateFormatRequested: (paper, version) =>
              generated.add('$paper:$version'),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(
      find.byKey(const ValueKey('reader-pipeline-metadata')),
      findsNothing,
    );
    expect(find.text('must not be visible'), findsNothing);
    await tester.tap(find.byKey(const ValueKey('reader-more')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('reader-menu-generate')));
    await tester.pumpAndSettle();
    expect(find.text('Prose Summary'), findsNothing);
    await tester.tap(
      find.byKey(const ValueKey('generate-format-aspect_matrix_v1')),
    );
    await tester.pumpAndSettle();

    expect(generated, <String>['$paperId:$aspectMatrixV1']);
    viewModel.dispose();
  });

  testWidgets('reader blocks malicious content and unsafe link actions', (
    tester,
  ) async {
    final unsafeReport = ReaderReport(
      id: report.id,
      title: report.title,
      authors: report.authors,
      markdown: "<script>alert('x')</script>\n[Unsafe](javascript:blocked)",
      sourceUri: 'https://arxiv.org/abs/2502.07071',
      pdfUri: 'https://arxiv.org/pdf/2502.07071',
    );
    final viewModel = ReaderViewModel(
      repository: FakeReaderRepository(reports: <ReaderReport>[unsafeReport]),
      reportId: report.id,
    );
    await tester.pumpWidget(
      MaterialApp(home: ReaderScreen(viewModel: viewModel)),
    );
    await tester.pumpAndSettle();

    expect(find.textContaining('<script>'), findsNothing);
    expect(find.textContaining('alert'), findsNothing);
    expect(
      find.byKey(const ValueKey('reader-safety-notice-0')),
      findsOneWidget,
    );
    expect(find.byKey(const ValueKey('reader-blocked-link-1')), findsOneWidget);
    viewModel.dispose();
  });

  testWidgets('safe source action uses injected external-link boundary', (
    tester,
  ) async {
    final opener = _RecordingLinkOpener();
    final linkReport = ReaderReport(
      id: report.id,
      title: report.title,
      authors: report.authors,
      markdown: '',
      sourceUri: report.sourceUri,
      pdfUri: report.pdfUri,
    );
    final viewModel = ReaderViewModel(
      repository: FakeReaderRepository(reports: <ReaderReport>[linkReport]),
      reportId: report.id,
    );
    await tester.pumpWidget(
      MaterialApp(
        home: ReaderScreen(viewModel: viewModel, externalLinkOpener: opener),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const ValueKey('reader-open-source')));
    expect(opener.opened, <String>[linkReport.sourceUri]);
    viewModel.dispose();
  });

  testWidgets('guarded report route renders reader only for scoped resource', (
    tester,
  ) async {
    await tester.pumpWidget(
      CortexResearchApp(
        session: SessionState(
          isActive: true,
          scopedResourceIds: {ReaderFixtures.reportId},
        ),
        initialPath: AppRoutes.report(ReaderFixtures.reportId),
        legacyReaderRepository: FakeReaderRepository(
          reports: ReaderFixtures.reports(),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(
      find.text('Reliable Retrieval for Small Research Teams'),
      findsWidgets,
    );
    expect(find.byKey(const ValueKey('reader-status')), findsOneWidget);
  });
}

class _ReaderFormatsApi implements ReportFormatsApi {
  /// Mengembalikan format tersimpan untuk pengujian aksi reader.
  @override
  Future<ApiResult<ReportFormats>> listFormatsForPaper({
    required String paperId,
    required ApiRequestMetadata metadata,
  }) async => ApiResult<ReportFormats>.success(
    ReportFormats(
      items: <ReportFormatItem>[
        ReportFormatItem(
          reportId: '44444444-4444-4444-4444-444444444444',
          pipelineVersion: proseSummaryV1,
          formatLabel: 'Prose Summary',
          generatedAt: DateTime.utc(2026, 10, 1),
        ),
      ],
    ),
  );
}

class _RecordingLinkOpener implements ExternalLinkOpener {
  final List<String> opened = <String>[];

  @override
  Future<void> open(String uri) async {
    opened.add(uri);
  }
}
