/// Pengujian referensi custom, dokumen Reader dan pemilih format lintas fitur.
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_api.dart';
import 'package:cortex_research_client/features/report_formats/report_format_reference.dart';
import 'package:cortex_research_client/features/report_formats/format_catalog_dialog.dart';
import 'package:cortex_research_client/features/core_workflows/core_workflow_repository.dart';
import 'package:cortex_research_client/features/explore/core_explore_repository.dart';
import 'package:cortex_research_client/features/reader/v2_report_presentation.dart';
import 'support/fake_core_api_client.dart';

const formatId = '19a0059d-7429-404f-8b0f-96e015f10e92';
const paperId = '9cf8ccea-9f36-4a71-b663-8dea6c280d3f';
const jobId = 'f2cef60a-c868-4256-bad6-ef2547abc896';

/// Membuat referensi dari metadata katalog pada revisi yang dipilih pengguna.
ResolvedFormatReference reference(String id) => ResolvedFormatReference(
  identity: FormatIdentity(key: id, isCustom: true),
  revision: 7,
);

void main() {
  ApiRequestMetadata metadata({String? idempotencyKey}) =>
      ApiRequestMetadata(correlationId: jobId, idempotencyKey: idempotencyKey);

  test(
    'shared reports endpoint sends custom identity and parses its acknowledgement',
    () async {
      final client = FakeCoreApiClient()
        ..respondWith(
          '/v1/reports/generate',
          ApiResult.success({
            'job_id': jobId,
            'paper_id': paperId,
            'pipeline_version': 'custom_format_v1',
            'format_id': formatId,
            'format_revision': 7,
            'status': 'queued',
          }),
        );
      final result = await CoreReportPipelineApi(client: client)
          .submitReference(
            paperId: paperId,
            reference: reference(formatId),
            metadata: metadata(idempotencyKey: 'custom-client-report-0001'),
          );
      expect(result.isSuccess, isTrue);
      expect(result.value!.formatId, formatId);
      expect(result.value!.formatRevision, 7);
      expect(client.requests.single.body, {
        'paper_id': paperId,
        'format_id': formatId,
        'format_revision': 7,
      });
    },
  );

  test(
    'manual and Explore send full custom reference without builtin pipeline',
    () async {
      final client = FakeCoreApiClient()
        ..respondWith(
          '/v1/papers/manual',
          ApiResult.success({
            'outcome': 'queued',
            'paper_id': paperId,
            'job_id': jobId,
            'resolved_revision': 'v1',
            'status': 'queued',
          }),
        )
        ..respondWith(
          '/v1/custom-search/$jobId/generate',
          ApiResult.success({
            'generated_count': 1,
            'skipped_count': 0,
            'generated_papers': [
              {'paper_id': paperId, 'job_id': jobId, 'title': 'A paper'},
            ],
          }),
        );
      await CoreWorkflowRepository(
        client: client,
        metadataFactory: metadata,
      ).submitManualArxiv(
        input: '2401.00001v1',
        withdrawnConfirmation: false,
        pipelineVersion: null,
        formatReference: reference(formatId),
      );
      await CoreExploreRepository(
        client: client,
        metadataFactory: metadata,
      ).generate(
        sessionId: jobId,
        candidateIds: [paperId],
        pipelineVersion: null,
        formatReference: reference(formatId),
      );
      for (final request in client.requests) {
        final body = request.body as Map;
        expect(body['format_id'], formatId);
        expect(body['format_revision'], 7);
        expect(body.containsKey('pipeline_version'), isFalse);
      }
    },
  );

  test(
    'custom artifact uses the same document adapter as Studio preview',
    () async {
      final client = FakeCoreApiClient()
        ..respondWith(
          '/v1/reports/$paperId',
          ApiResult.success({
            'report_id': paperId,
            'paper_id': paperId,
            'pipeline_version': 'custom_format_v1',
            'format_id': formatId,
            'format_revision': 7,
            'format_label': 'Problem and solution',
            'markdown_content': '# Fallback',
            'generated_at': '2026-11-07T00:00:00Z',
            'document': {
              'schema_version': 'report-document@1.0',
              'title': 'Actual paper',
              'source_identifier': '2401.00001v1',
              'sections': [
                {
                  'id': 'problem',
                  'title': 'Problem',
                  'blocks': [
                    {
                      'type': 'paragraph',
                      'text': '**Problem:** original evidence.',
                      'evidence': [],
                    },
                  ],
                },
              ],
            },
          }),
        );
      final result = await CoreReportPipelineApi(
        client: client,
      ).getReport(reportId: paperId, metadata: metadata());
      expect(result.isSuccess, isTrue);
      final report = V2ReportPresentation.fromArtifact(artifact: result.value!);
      expect(report.title, 'Actual paper');
      expect(report.markdown, contains('**Problem:** original evidence.'));
      expect(report.paperId, paperId);
    },
  );

  testWidgets('generation picker excludes only matching custom identity', (
    tester,
  ) async {
    ReportFormatOption? chosen;
    final first = ReportFormatOption(
      name: 'Existing format',
      reference: reference(formatId),
    );
    final second = ReportFormatOption(
      name: 'Another format',
      reference: reference(paperId),
    );
    await tester.pumpWidget(
      MaterialApp(
        home: Builder(
          builder: (context) => Scaffold(
            body: TextButton(
              onPressed: () => showFormatCatalogDialog(
                context,
                load: () async => ApiResult.success([first, second]),
                excluded: {first.reference.identity},
                onSave: (option) async => chosen = option,
              ),
              child: const Text('Choose'),
            ),
          ),
        ),
      ),
    );
    await tester.tap(find.text('Choose'));
    await tester.pumpAndSettle();
    expect(find.text('Existing format'), findsNothing);
    expect(find.text('Another format'), findsOneWidget);
    await tester.tap(find.text('Another format'));
    await tester.pump();
    await tester.tap(find.text('Use format'));
    await tester.pumpAndSettle();
    expect(chosen!.reference.identity.key, paperId);
  });
}
