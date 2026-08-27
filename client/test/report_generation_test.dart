// Purpose: verify submit/poll/read flow and safe v2 reader presentation.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/app.dart';
import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/navigation/app_routes.dart';
import 'package:cortex_research_client/features/report_pipeline/report_generation_view_model.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_api.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_models.dart';

void main() {
  const paperId = '11111111-1111-1111-1111-111111111111';
  const jobId = '22222222-2222-2222-2222-222222222222';
  const reportId = '33333333-3333-3333-3333-333333333333';

  test(
    'generation view model preserves one idempotency key then polls terminal state',
    () async {
      final api = _api();
      final metadata = <ApiRequestMetadata>[];
      final viewModel = ReportGenerationViewModel(
        paperId: paperId,
        api: api,
        metadataFactory: ({String? idempotencyKey}) {
          final value = ApiRequestMetadata(
            correlationId: '44444444-4444-4444-4444-444444444444',
            idempotencyKey: idempotencyKey,
          );
          metadata.add(value);
          return value;
        },
        idempotencyKeyFactory: () => 'report-v2-stable-idempotency-key',
      );

      await viewModel.submit();
      expect(viewModel.state.status, ReportGenerationViewStatus.queued);
      expect(api.submittedPaperIds, <String>[paperId]);
      expect(
        metadata.single.idempotencyKey,
        'report-v2-stable-idempotency-key',
      );

      await viewModel.refreshStatus();
      expect(viewModel.state.status, ReportGenerationViewStatus.succeeded);
      expect(viewModel.state.job?.reportId, reportId);
      expect(api.polledJobIds, <String>[jobId]);
      viewModel.dispose();
    },
  );

  testWidgets('scoped client can submit, poll, open, and render a v2 report', (
    tester,
  ) async {
    await tester.pumpWidget(
      CortexResearchApp(
        session: const SessionState(
          isActive: true,
          scopedResourceIds: <String>{paperId, reportId},
        ),
        initialPath: AppRoutes.reportGenerate(paperId),
        reportPipelineApi: _api(),
        reportRequestMetadataFactory: ({String? idempotencyKey}) =>
            ApiRequestMetadata(
              correlationId: '44444444-4444-4444-4444-444444444444',
              idempotencyKey: idempotencyKey,
            ),
        reportAssetBaseUri: Uri.parse('https://core.example/'),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const ValueKey('report-generation-submit')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('report-generation-refresh')));
    await tester.pumpAndSettle();
    expect(
      find.byKey(const ValueKey('report-generation-open')),
      findsOneWidget,
    );

    await tester.tap(find.byKey(const ValueKey('report-generation-open')));
    await tester.pumpAndSettle();
    expect(
      find.byKey(const ValueKey('reader-pipeline-metadata')),
      findsOneWidget,
    );
    expect(find.text('Versi report: html_single_paper_v2'), findsOneWidget);
    expect(
      find.byKey(const ValueKey('reader-offline-math-status')),
      findsOneWidget,
    );
    expect(find.byKey(const ValueKey('reader-signal')), findsOneWidget);
    expect(
      find.byKey(const ValueKey('reader-figure-figure-1')),
      findsOneWidget,
    );
    expect(find.textContaining('script'), findsNothing);
  });
}

FakeReportPipelineApi _api() => FakeReportPipelineApi(
  submitHandler: (paper, metadata) async => ApiResult.success(
    ReportGenerationSubmission(
      jobId: '22222222-2222-2222-2222-222222222222',
      paperId: '11111111-1111-1111-1111-111111111111',
      pipelineVersion: htmlSinglePaperV2,
      status: ReportGenerationStatus.queued,
    ),
  ),
  statusHandler: (job, metadata) async => ApiResult.success(
    ReportGenerationState(
      jobId: '22222222-2222-2222-2222-222222222222',
      paperId: '11111111-1111-1111-1111-111111111111',
      pipelineVersion: htmlSinglePaperV2,
      status: ReportGenerationStatus.succeeded,
      reportId: '33333333-3333-3333-3333-333333333333',
      updatedAt: DateTime.utc(2026, 8, 27),
    ),
  ),
  reportHandler: (report, metadata) async => ApiResult.success(
    ReportArtifactRead(
      reportId: '33333333-3333-3333-3333-333333333333',
      paperId: '11111111-1111-1111-1111-111111111111',
      pipelineVersion: htmlSinglePaperV2,
      markdownContent: '''# Original English Title

## Abstract

Prose Bahasa Indonesia dengan formula \\(x^2\\).

<!-- cortex-visual:figure-1 -->
''',
      htmlContent:
          '''<article class="cortex-report" data-pipeline-version="html_single_paper_v2"><style data-katex-runtime="offline-static-v1"></style><figure class="report-visual" data-visual-id="figure-1"><img src="/assets/figure-1.png" alt="Arsitektur"><figcaption>Arsitektur &amp; evaluasi</figcaption></figure><script>ignored</script></article>''',
      renderedHtmlHash:
          'sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',
      signal: const <String, Object?>{'decision': 'lanjutkan'},
      generatedAt: DateTime.utc(2026, 8, 27),
    ),
  ),
);
