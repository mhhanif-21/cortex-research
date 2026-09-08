// Purpose: verify S6-T05 pending ordering, report job states, retryability, and accessibility.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/app.dart';
import 'package:cortex_research_client/core/navigation/app_routes.dart';
import 'package:cortex_research_client/features/pending/pending_models.dart';
import 'package:cortex_research_client/features/pending/pending_screen.dart';
import 'package:cortex_research_client/features/pending/pending_view_model.dart';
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

  testWidgets('empty pending state provides guidance', (tester) async {
    final viewModel = PendingViewModel(
      repository: FakePendingRepository(papers: const <PendingPaper>[]),
    );
    await tester.pumpWidget(
      MaterialApp(home: PendingScreen(viewModel: viewModel)),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('pending-empty')), findsOneWidget);
    expect(find.textContaining('Belum ada paper tertunda'), findsOneWidget);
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

    expect(
      find.byKey(ValueKey('pending-card-${pending.paper.id}')),
      findsOneWidget,
    );
    expect(
      find.byKey(ValueKey('pending-generate-${pending.paper.id}')),
      findsOneWidget,
    );
    await tester.tap(
      find.byKey(ValueKey('pending-generate-${pending.paper.id}')),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('pending-job-banner')), findsOneWidget);
    expect(find.text('Coba lagi'), findsOneWidget);
    expect(
      find.bySemanticsLabel('Generasi report gagal: Upstream belum tersedia.'),
      findsOneWidget,
    );
    viewModel.dispose();
  });

  testWidgets('pending route renders through the guarded app shell', (
    tester,
  ) async {
    await tester.pumpWidget(
      const CortexResearchApp(
        session: SessionState(isActive: true),
        initialPath: AppRoutes.pending,
      ),
    );
    await tester.pumpAndSettle();

    expect(find.textContaining('Pending ('), findsOneWidget);
    expect(
      find.text('Reliable Retrieval for Small Research Teams'),
      findsOneWidget,
    );
  });

  testWidgets('pending screen processing tab calls onReportGenerationRequested with jobId', (
    tester,
  ) async {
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
      repository: FakePendingRepository(processingPapers: <PendingPaper>[pending]),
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
    await tester.pumpAndSettle();

    // Switch to processing tab
    await tester.tap(find.textContaining('Sedang Diproses'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 200));

    expect(find.text('Sedang Dianalisis'), findsOneWidget);
    expect(find.text('Lihat Progress'), findsOneWidget);

    await tester.tap(find.text('Lihat Progress'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 200));

    expect(capturedPaperId, '99999999-9999-9999-9999-999999999999');
    expect(capturedJobId, 'job-processing-123');
    viewModel.dispose();
  });
}
