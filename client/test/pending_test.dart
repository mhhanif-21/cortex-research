// Purpose: verify S6-T05 pending ordering, report job states, retryability, and accessibility.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/navigation/app_routes.dart';
import 'package:cortex_research_client/core/widgets/primary_navigation_shell.dart';
import 'package:cortex_research_client/features/pending/core_pending_repository.dart';
import 'package:cortex_research_client/features/pending/pending_models.dart';
import 'support/fake_core_api_client.dart';
import 'support/fake_repositories.dart';
import 'support/fixtures.dart';
import 'package:cortex_research_client/features/pending/pending_screen.dart';
import 'package:cortex_research_client/features/pending/pending_view_model.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_api.dart';
import 'package:cortex_research_client/features/today/today_models.dart';

void main() {
  final fixtures = TodayFixtures.papers();

  PendingPaper pendingPaper({
    required String id,
    required DateTime deferredAtUtc,
  }) {
    final paper = fixtures.first.copyWith(status: PaperStatus.deferred);
    return PendingPaper(
      paper: DailyPaper(
        id: id,
        title: paper.title,
        authors: paper.authors,
        topic: paper.topic,
        abstractSnippet: paper.abstractSnippet,
        category: paper.category,
        sourceUrl: paper.sourceUrl,
        status: PaperStatus.deferred,
      ),
      deferredAtUtc: deferredAtUtc,
    );
  }

  test('pending papers are ordered newest first', () async {
    final older = pendingPaper(
      id: '33333333-3333-3333-3333-333333333333',
      deferredAtUtc: DateTime.utc(2026, 8, 16),
    );
    final newer = pendingPaper(
      id: '44444444-4444-4444-4444-444444444444',
      deferredAtUtc: DateTime.utc(2026, 8, 17),
    );
    final viewModel = PendingViewModel(
      repository: FakePendingRepository(papers: <PendingPaper>[older, newer]),
    );

    await viewModel.load();

    expect(viewModel.state.papers.map((item) => item.paper.id), <String>[
      newer.paper.id,
      older.paper.id,
    ]);
    viewModel.dispose();
  });

  test('successful generation removes the paper after sync', () async {
    final pending = pendingPaper(
      id: '55555555-5555-5555-5555-555555555555',
      deferredAtUtc: DateTime.utc(2026, 8, 17),
    );
    final repository = FakePendingRepository(
      papers: <PendingPaper>[pending],
      generationHandler: (_) async =>
          ReportGenerationOutcome.ready(jobId: 'job-001'),
    );
    final viewModel = PendingViewModel(repository: repository);

    await viewModel.load();
    await viewModel.generateReport(pending.paper.id);

    expect(repository.generatedPaperIds, <String>[pending.paper.id]);
    expect(viewModel.state.papers, isEmpty);
    expect(viewModel.state.generationState, ReportGenerationState.ready);
    expect(viewModel.state.jobId, 'job-001');
    viewModel.dispose();
  });

  test(
    'terminal failure keeps paper available and exposes retry policy',
    () async {
      final pending = pendingPaper(
        id: '66666666-6666-6666-6666-666666666666',
        deferredAtUtc: DateTime.utc(2026, 8, 17),
      );
      final viewModel = PendingViewModel(
        repository: FakePendingRepository(
          papers: <PendingPaper>[pending],
          generationHandler: (_) async => ReportGenerationOutcome.failed(
            message: 'Generasi belum berhasil. Coba lagi sesuai policy.',
          ),
        ),
      );

      await viewModel.load();
      await viewModel.generateReport(pending.paper.id);

      expect(viewModel.state.papers, hasLength(1));
      expect(viewModel.state.generationState, ReportGenerationState.failed);
      expect(viewModel.state.retryAllowed, isTrue);
      viewModel.dispose();
    },
  );

  test('quota state keeps paper and shows retryable quota outcome', () async {
    final pending = pendingPaper(
      id: '77777777-7777-7777-7777-777777777777',
      deferredAtUtc: DateTime.utc(2026, 8, 17),
    );
    final viewModel = PendingViewModel(
      repository: FakePendingRepository(
        papers: <PendingPaper>[pending],
        generationHandler: (_) async => ReportGenerationOutcome.quota(),
      ),
    );

    await viewModel.load();
    await viewModel.generateReport(pending.paper.id);

    expect(viewModel.state.papers, hasLength(1));
    expect(viewModel.state.generationState, ReportGenerationState.quota);
    expect(viewModel.state.retryAllowed, isTrue);
    viewModel.dispose();
  });

  test(
    'Core Pending maps report_failed papers from the failed endpoint',
    () async {
      final client = FakeCoreApiClient()
        ..respondWith<Object?>(
          '/v1/papers?status=report_failed&page_size=100',
          ApiResult<Object?>.success(<String, Object?>{
            'items': <Object?>[
              <String, Object?>{
                'id': 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb',
                'arxiv_id': '2501.00002',
                'title': 'Failed report paper',
                'authors': <String>['Author'],
                'abstract_en': 'Abstract',
                'status': 'REPORT_FAILED',
                'updated_at': '2026-09-08T00:00:00Z',
              },
            ],
            'next_cursor': null,
          }),
        );
      final repository = CorePendingRepository(
        client: client,
        reportApi: CoreReportPipelineApi(client: client),
        metadataFactory: ({String? idempotencyKey}) =>
            const ApiRequestMetadata(correlationId: 'corr-pending'),
      );

      final result = await repository.loadFailed();

      expect(result.syncState.name, 'ready');
      expect(result.papers.single.reportFailed, isTrue);
      expect(
        client.requests.single.path,
        '/v1/papers?status=report_failed&page_size=100',
      );
    },
  );

  test('failed papers remain in the needs-attention state', () async {
    final failed = PendingPaper(
      paper: DailyPaper(
        id: 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb',
        title: 'Failed report paper',
        authors: 'Author',
        topic: '',
        abstractSnippet: 'Abstract',
        category: '',
        sourceUrl: 'https://arxiv.org/abs/2501.00002',
        status: PaperStatus.rejected,
      ),
      deferredAtUtc: DateTime.utc(2026, 9, 8),
      reportFailed: true,
    );
    final viewModel = PendingViewModel(
      repository: FakePendingRepository(failedPapers: <PendingPaper>[failed]),
    );

    await viewModel.load();
    expect(viewModel.state.failedPapers, hasLength(1));
    expect(viewModel.state.failedPapers.single.reportFailed, isTrue);
    viewModel.dispose();
  });

  testWidgets('empty pending state provides guidance', (tester) async {
    final viewModel = PendingViewModel(
      repository: FakePendingRepository(papers: const <PendingPaper>[]),
    );
    await tester.pumpWidget(
      MaterialApp(home: PendingScreen(viewModel: viewModel)),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('activity-empty')), findsOneWidget);
    expect(find.text('Nothing is generating'), findsOneWidget);
    viewModel.dispose();
  });

  testWidgets('pending screen exposes job banner and retry action', (
    tester,
  ) async {
    final pending = pendingPaper(
      id: '88888888-8888-8888-8888-888888888888',
      deferredAtUtc: DateTime.utc(2026, 8, 17),
    );
    final viewModel = PendingViewModel(
      repository: FakePendingRepository(
        papers: <PendingPaper>[pending],
        generationHandler: (_) async =>
            ReportGenerationOutcome.failed(message: 'Upstream belum tersedia.'),
      ),
    );
    await tester.pumpWidget(
      MaterialApp(home: PendingScreen(viewModel: viewModel)),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const ValueKey('activity-tab-deferred')));
    await tester.pumpAndSettle();

    expect(
      find.byKey(ValueKey('pending-card-${pending.paper.id}')),
      findsOneWidget,
    );
    expect(
      find.byKey(ValueKey('pending-generate-${pending.paper.id}')),
      findsOneWidget,
    );
    await tester.ensureVisible(
      find.byKey(ValueKey('pending-generate-${pending.paper.id}')),
    );
    await tester.pumpAndSettle();
    await tester.tap(
      find.byKey(ValueKey('pending-generate-${pending.paper.id}')),
    );
    await tester.pumpAndSettle();

    expect(viewModel.state.generationState, ReportGenerationState.failed);
    final scrollable = tester.state<ScrollableState>(
      find.byType(Scrollable).first,
    );
    scrollable.position.jumpTo(scrollable.position.minScrollExtent);
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('pending-job-banner')), findsOneWidget);
    expect(find.text('Retry'), findsOneWidget);
    expect(
      find.bySemanticsLabel(
        'Report generation failed: Upstream belum tersedia.',
      ),
      findsOneWidget,
    );
    viewModel.dispose();
  });

  testWidgets('pending screen renders through the primary shell', (
    tester,
  ) async {
    final viewModel = PendingViewModel(repository: FakePendingRepository());
    await tester.pumpWidget(
      MaterialApp(
        home: PrimaryNavigationShell(
          currentPath: AppRoutes.pending,
          onNotificationsRequested: () {},
          tabs: <Widget>[
            const SizedBox.shrink(),
            PendingScreen(viewModel: viewModel),
            const SizedBox.shrink(),
            const SizedBox.shrink(),
          ],
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Activity'), findsWidgets);
    await tester.tap(find.byKey(const ValueKey('activity-tab-deferred')));
    await tester.pumpAndSettle();
    expect(
      find.text('Reliable Retrieval for Small Research Teams'),
      findsOneWidget,
    );
    viewModel.dispose();
  });

  testWidgets(
    'pending screen processing tab calls onReportGenerationRequested with jobId',
    (tester) async {
      final pending = PendingPaper(
        paper: DailyPaper(
          id: '99999999-9999-9999-9999-999999999999',
          title: 'Processing Paper A',
          authors: 'Author Test',
          topic: 'NLP',
          abstractSnippet: 'Abstract test',
          category: 'cs.CL',
          sourceUrl: 'https://arxiv.org/abs/2501.99999',
          status: PaperStatus.accepted,
        ),
        deferredAtUtc: DateTime.utc(2026, 9, 8),
        jobId: 'job-processing-123',
      );
      String? capturedPaperId;
      String? capturedJobId;

      final viewModel = PendingViewModel(
        repository: FakePendingRepository(
          processingPapers: <PendingPaper>[pending],
        ),
      );

      await tester.pumpWidget(
        MaterialApp(
          home: PendingScreen(
            viewModel: viewModel,
            onReportGenerationRequested: (paperId, jobId) {
              capturedPaperId = paperId;
              capturedJobId = jobId;
            },
          ),
        ),
      );
      // Indikator proses terus beranimasi sehingga pembangunan data memakai pump terbatas.
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 200));

      expect(
        find.descendant(
          of: find.byKey(const ValueKey('activity-tab-processing')),
          matching: find.text('Processing'),
        ),
        findsOneWidget,
      );
      expect(find.text('View progress'), findsOneWidget);

      await tester.ensureVisible(find.text('View progress'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 200));
      await tester.tap(find.text('View progress'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 200));

      expect(capturedPaperId, '99999999-9999-9999-9999-999999999999');
      expect(capturedJobId, 'job-processing-123');
      viewModel.dispose();
    },
  );

  testWidgets('Activity failed tab shows failure and retry action', (
    tester,
  ) async {
    final failed = PendingPaper(
      paper: DailyPaper(
        id: 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb',
        title: 'Failed report paper',
        authors: 'Author',
        topic: '',
        abstractSnippet: 'Abstract',
        category: '',
        sourceUrl: 'https://arxiv.org/abs/2501.00002',
        status: PaperStatus.rejected,
      ),
      deferredAtUtc: DateTime.utc(2026, 9, 8),
      reportFailed: true,
    );
    final repository = FakePendingRepository(
      failedPapers: <PendingPaper>[failed],
      generationHandler: (_) async =>
          ReportGenerationOutcome.ready(jobId: 'job-retry'),
    );
    final viewModel = PendingViewModel(repository: repository);
    await tester.pumpWidget(
      MaterialApp(home: PendingScreen(viewModel: viewModel)),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const ValueKey('activity-tab-failed')));
    await tester.pumpAndSettle();

    expect(
      find.byKey(ValueKey('pending-card-${failed.paper.id}')),
      findsOneWidget,
    );
    expect(find.byKey(const ValueKey('pending-failed-badge')), findsOneWidget);
    expect(find.text('Report failed'), findsOneWidget);
    expect(find.text('Retry'), findsOneWidget);

    await tester.ensureVisible(
      find.byKey(ValueKey('pending-retry-${failed.paper.id}')),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(ValueKey('pending-retry-${failed.paper.id}')));
    await tester.pumpAndSettle();

    expect(repository.generatedPaperIds, <String>[failed.paper.id]);
    expect(viewModel.state.failedPapers, isEmpty);
    viewModel.dispose();
  });

  testWidgets(
    'Activity shortcuts route to Explore and manual arXiv when loading fails',
    (tester) async {
      final viewModel = PendingViewModel(
        repository: FakePendingRepository(
          loadResult: PendingLoadResult.failure('Connection unavailable.'),
        ),
      );
      await tester.pumpWidget(
        MaterialApp(
          home: PendingScreen(viewModel: viewModel),
          routes: <String, WidgetBuilder>{
            AppRoutes.explore: (_) =>
                const Scaffold(body: Text('Explore destination')),
            AppRoutes.manualArxiv: (_) =>
                const Scaffold(body: Text('Manual arXiv destination')),
          },
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('activity-tab-deferred')));
      await tester.pumpAndSettle();
      expect(find.text('Deferred could not be loaded'), findsOneWidget);

      await tester.tap(find.byKey(const ValueKey('activity-custom-research')));
      await tester.pumpAndSettle();
      expect(find.text('Explore destination'), findsOneWidget);
      await tester.binding.handlePopRoute();
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('activity-manual-arxiv')));
      await tester.pumpAndSettle();
      expect(find.text('Manual arXiv destination'), findsOneWidget);
      viewModel.dispose();
    },
  );

  testWidgets('Activity tabs switch and keep the shortcut card visible', (
    tester,
  ) async {
    final pending = pendingPaper(
      id: 'cccccccc-cccc-cccc-cccc-cccccccccccc',
      deferredAtUtc: DateTime.utc(2026, 8, 17),
    );
    final viewModel = PendingViewModel(
      repository: FakePendingRepository(papers: <PendingPaper>[pending]),
    );
    await tester.pumpWidget(
      MaterialApp(home: PendingScreen(viewModel: viewModel)),
    );
    await tester.pumpAndSettle();

    expect(
      find.descendant(
        of: find.byKey(const ValueKey('activity-tab-processing')),
        matching: find.text('Processing'),
      ),
      findsOneWidget,
    );
    expect(find.text('Deferred'), findsOneWidget);
    expect(find.text('Completed'), findsNothing);
    expect(find.text('Failed'), findsOneWidget);
    expect(
      find.byKey(const ValueKey('activity-empty-processing')),
      findsOneWidget,
    );
    expect(
      find.byKey(const ValueKey('activity-custom-research')),
      findsOneWidget,
    );

    await tester.tap(find.byKey(const ValueKey('activity-tab-failed')));
    await tester.pumpAndSettle();

    expect(
      find.byKey(const ValueKey('activity-empty-processing')),
      findsNothing,
    );
    expect(find.byKey(const ValueKey('activity-empty-failed')), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('activity-tab-deferred')));
    await tester.pumpAndSettle();
    expect(
      find.byKey(ValueKey('pending-card-${pending.paper.id}')),
      findsOneWidget,
    );
    viewModel.dispose();
  });
}
