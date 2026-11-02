// Tujuan: memverifikasi shell Activity, detail kegagalan, serta siklus Generation
// pada enam kombinasi tema, teks besar, offline, partial, dan konfirmasi stop.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/ui/app_state_views.dart';
import 'package:cortex_research_client/features/pending/pending_failed_detail.dart';
import 'package:cortex_research_client/features/pending/pending_models.dart'
    hide ReportGenerationState;
import 'package:cortex_research_client/features/pending/pending_screen.dart';
import 'package:cortex_research_client/features/pending/pending_view_model.dart';
import 'package:cortex_research_client/features/report_pipeline/report_generation_screen.dart';
import 'package:cortex_research_client/features/report_pipeline/report_generation_view_model.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_models.dart';
import 'package:cortex_research_client/features/today/today_models.dart';
import 'support/fake_report_pipeline_api.dart';
import 'support/fake_repositories.dart';
import 'support/theme_conformance.dart';

const _paperId = '11111111-1111-1111-1111-111111111111';
const _jobId = '22222222-2222-2222-2222-222222222222';
const _reportId = '33333333-3333-3333-3333-333333333333';
const _correlationId = '44444444-4444-4444-4444-444444444444';

/// Membentuk paper Activity dengan alasan kegagalan opsional yang aman.
PendingPaper _pendingPaper({String? failureReason}) => PendingPaper(
  paper: const DailyPaper(
    id: _paperId,
    title: 'Routing Sparse Attention for Long-Context Retrieval',
    authors: 'Maya Putri, Jonas Okafor, Lin Chen',
    topic: 'Retrieval',
    abstractSnippet: 'A learned router decides which blocks to read.',
    category: 'cs.IR',
    sourceUrl: 'https://arxiv.org/abs/2610.04821',
    status: PaperStatus.deferred,
  ),
  deferredAtUtc: DateTime.utc(2026, 10, 14, 16, 5),
  failureReason: failureReason,
);

/// Membentuk estado job generasi yang sedang berjalan dengan kode gagal opsional.
ReportGenerationState _runningJob({String? failureCode}) =>
    ReportGenerationState(
      jobId: _jobId,
      paperId: _paperId,
      pipelineVersion: htmlSinglePaperV2,
      status: ReportGenerationStatus.running,
      failureCode: failureCode,
      paperTitle: 'Routing Sparse Attention for Long-Context Retrieval',
      paperAuthors: const <String>['Maya Putri', 'Jonas Okafor', 'Lin Chen'],
      updatedAt: DateTime.utc(2026, 10, 14, 16, 5),
    );

/// Membentuk estado job terminal sukses agar tidak ada polling aktif saat uji tema.
ReportGenerationState _succeededJob() => ReportGenerationState(
  jobId: _jobId,
  paperId: _paperId,
  pipelineVersion: htmlSinglePaperV2,
  status: ReportGenerationStatus.succeeded,
  reportId: _reportId,
  paperTitle: 'Routing Sparse Attention for Long-Context Retrieval',
  paperAuthors: const <String>['Maya Putri', 'Jonas Okafor', 'Lin Chen'],
  updatedAt: DateTime.utc(2026, 10, 14, 16, 5),
);

/// Membangun view model generasi dengan metadata uji yang deterministik.
ReportGenerationViewModel _generationViewModel({
  ReportGenerationState? initialJob,
  FakeReportPipelineApi? api,
}) => ReportGenerationViewModel(
  paperId: _paperId,
  api: api ?? FakeReportPipelineApi(),
  metadataFactory: ({String? idempotencyKey}) => ApiRequestMetadata(
    correlationId: _correlationId,
    idempotencyKey: idempotencyKey,
  ),
  initialJob: initialJob,
);

/// Menyiapkan API yang mengembalikan status berjalan agar layar tidak menjadi offline.
FakeReportPipelineApi _runningApi({String? failureCode}) =>
    FakeReportPipelineApi(
      statusHandler: (jobId, metadata) async =>
          ApiResult<ReportGenerationState>.success(
            _runningJob(failureCode: failureCode),
          ),
    );

/// Membungkus layar dengan pengaturan animasi yang deterministik.
Widget _host(Widget child) => MaterialApp(
  builder: (context, widget) => MediaQuery(
    data: MediaQuery.of(context).copyWith(disableAnimations: true),
    child: widget!,
  ),
  home: child,
);

void main() {
  testWidgets('activity renders on all six theme combinations', (tester) async {
    final viewModel = PendingViewModel(
      repository: FakePendingRepository(papers: const <PendingPaper>[]),
    );
    await pumpForAllThemes(
      tester,
      (context) => PendingScreen(viewModel: viewModel),
    );
    viewModel.dispose();
  });

  testWidgets('activity paper title matches the prototype typography', (
    tester,
  ) async {
    final paper = _pendingPaper();
    final model = PendingViewModel(
      repository: FakePendingRepository(papers: [paper]),
    );
    addTearDown(model.dispose);
    await tester.pumpWidget(_host(PendingScreen(viewModel: model)));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('activity-tab-deferred')));
    await tester.pumpAndSettle();
    final title = tester.widget<Text>(find.text(paper.paper.title));
    expect(title.style?.fontSize, 18);
    expect(title.style?.height, 1.25);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('activity empty state shows guidance actions', (tester) async {
    final viewModel = PendingViewModel(
      repository: FakePendingRepository(papers: const <PendingPaper>[]),
    );
    await tester.pumpWidget(_host(PendingScreen(viewModel: viewModel)));
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('activity-empty')), findsOneWidget);
    expect(find.text('Nothing is generating'), findsOneWidget);
    expect(find.text('Add a paper'), findsOneWidget);
    expect(find.text('Open Library'), findsOneWidget);
    viewModel.dispose();
  });

  testWidgets('activity renders without overflow at large text scale', (
    tester,
  ) async {
    final viewModel = PendingViewModel(
      repository: FakePendingRepository(
        failedPapers: <PendingPaper>[
          _pendingPaper(failureReason: 'The AI service was unavailable.'),
        ],
      ),
    );
    await pumpForAllThemes(
      tester,
      (context) => PendingScreen(viewModel: viewModel),
      textScale: 1.3,
    );
    viewModel.dispose();
  });

  testWidgets('failed detail shows a safe reason and retry action', (
    tester,
  ) async {
    var retried = false;
    final pending = _pendingPaper(
      failureReason: 'The AI service was unavailable.',
    );
    await tester.pumpWidget(
      _host(
        Scaffold(
          body: Builder(
            builder: (context) => TextButton(
              onPressed: () => Navigator.of(context).push(
                MaterialPageRoute<void>(
                  builder: (_) => FailedDetailScreen(
                    pending: pending,
                    onRetry: () => retried = true,
                  ),
                ),
              ),
              child: const Text('open detail'),
            ),
          ),
        ),
      ),
    );
    await tester.tap(find.text('open detail'));
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('failed-detail')), findsOneWidget);
    expect(find.text('Report failed'), findsOneWidget);
    expect(find.byKey(const ValueKey('failed-detail-reason')), findsOneWidget);
    expect(find.text('The AI service was unavailable.'), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('failed-detail-retry')));
    await tester.pumpAndSettle();
    expect(retried, isTrue);
  });

  testWidgets('failed detail hides internal failure details', (tester) async {
    final pending = _pendingPaper(
      failureReason: 'Traceback at provider_x with token=abc123',
    );
    await tester.pumpWidget(_host(FailedDetailScreen(pending: pending)));
    await tester.pumpAndSettle();

    expect(
      find.text('The AI step did not finish. Nothing was saved.'),
      findsOneWidget,
    );
    expect(find.textContaining('Traceback'), findsNothing);
    expect(find.textContaining('token'), findsNothing);
  });

  testWidgets('generation renders progress and running status', (tester) async {
    final viewModel = _generationViewModel(
      initialJob: _runningJob(),
      api: _runningApi(),
    );
    await tester.pumpWidget(
      _host(ReportGenerationScreen(viewModel: viewModel)),
    );
    await tester.pumpAndSettle();

    expect(find.byType(AppProgressSteps), findsOneWidget);
    expect(find.text('3 of 4 · AI analysis'), findsOneWidget);
    expect(find.text('In progress'), findsWidgets);
    expect(
      find.byKey(const ValueKey('report-generation-status')),
      findsOneWidget,
    );

    await tester.pumpWidget(const SizedBox.shrink());
    viewModel.dispose();
  });

  testWidgets('generation renders on all six theme combinations', (
    tester,
  ) async {
    final viewModel = _generationViewModel(initialJob: _succeededJob());
    await pumpForAllThemes(
      tester,
      (context) => ReportGenerationScreen(viewModel: viewModel),
    );
    viewModel.dispose();
  });

  testWidgets('generation renders without overflow at large text scale', (
    tester,
  ) async {
    final viewModel = _generationViewModel(initialJob: _succeededJob());
    await pumpForAllThemes(
      tester,
      (context) => ReportGenerationScreen(viewModel: viewModel),
      textScale: 1.3,
    );
    viewModel.dispose();
  });

  testWidgets('stop confirm keeps tracking on cancel and stops on confirm', (
    tester,
  ) async {
    final viewModel = _generationViewModel(
      initialJob: _runningJob(),
      api: _runningApi(),
    );
    await tester.pumpWidget(
      _host(ReportGenerationScreen(viewModel: viewModel)),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const ValueKey('report-generation-stop')));
    await tester.pumpAndSettle();
    expect(find.text('Stop this report?'), findsOneWidget);

    await tester.tap(find.text('Keep going'));
    await tester.pumpAndSettle();
    expect(viewModel.state.isStopped, isFalse);
    expect(
      find.byKey(const ValueKey('report-generation-stop')),
      findsOneWidget,
    );

    await tester.tap(find.byKey(const ValueKey('report-generation-stop')));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, 'Stop report'));
    await tester.pumpAndSettle();

    expect(viewModel.state.isStopped, isTrue);
    expect(find.textContaining('Tracking stopped on this phone'), findsWidgets);
    expect(find.byKey(const ValueKey('report-generation-stop')), findsNothing);
    viewModel.dispose();
  });

  testWidgets(
    'generation offline state shows reconnect without fake progress',
    (tester) async {
      final api = FakeReportPipelineApi(
        submitHandler: (paperId, metadata) async =>
            ApiResult<ReportGenerationSubmission>.failure(
              ApiError.fromStatusCode(503),
            ),
      );
      final viewModel = _generationViewModel(api: api);
      await viewModel.submit();

      await tester.pumpWidget(
        _host(ReportGenerationScreen(viewModel: viewModel)),
      );
      await tester.pumpAndSettle();

      expect(find.byKey(const ValueKey('app-offline-banner')), findsOneWidget);
      expect(find.byType(AppProgressSteps), findsNothing);
      expect(
        find.byKey(const ValueKey('report-generation-try-again')),
        findsOneWidget,
      );
      viewModel.dispose();
    },
  );

  testWidgets('generation partial state shows the partial banner', (
    tester,
  ) async {
    final viewModel = _generationViewModel(
      initialJob: _runningJob(failureCode: 'PARTIAL_SECTIONS'),
      api: _runningApi(failureCode: 'PARTIAL_SECTIONS'),
    );
    await tester.pumpWidget(
      _host(ReportGenerationScreen(viewModel: viewModel)),
    );
    await tester.pumpAndSettle();

    expect(
      find.byKey(const ValueKey('report-generation-partial')),
      findsOneWidget,
    );
    await tester.pumpWidget(const SizedBox.shrink());
    viewModel.dispose();
  });
}
