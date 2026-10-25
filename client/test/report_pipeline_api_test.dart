// Purpose: verify Batch 7 maps Core v2 JSON and headers without raw leakage.

import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'support/fake_core_api_client.dart';
import 'package:cortex_research_client/core/api/http_core_api_client.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_api.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_models.dart';

void main() {
  const paperId = '11111111-1111-1111-1111-111111111111';
  const jobId = '22222222-2222-2222-2222-222222222222';
  const reportId = '33333333-3333-3333-3333-333333333333';
  const metadata = ApiRequestMetadata(
    correlationId: '44444444-4444-4444-4444-444444444444',
    idempotencyKey: 'report-v2-idempotency-001',
  );

  test(
    'Core adapter submits default-format payload with Core idempotency header',
    () async {
      final client = FakeCoreApiClient();
      client.respondWith<Object?>(
        '/v1/reports/generate',
        ApiResult<Object?>.success(<String, Object?>{
          'job_id': jobId,
          'paper_id': paperId,
          'pipeline_version': htmlSinglePaperV2,
          'status': 'queued',
          'idempotency_key': 'report-v2-idempotency-001',
        }),
      );

      final result = await CoreReportPipelineApi(
        client: client,
      ).submit(paperId: paperId, metadata: metadata);

      expect(result.isSuccess, isTrue);
      expect(result.value?.jobId, jobId);
      expect(client.requests.single.path, '/v1/reports/generate');
      expect(
        client.requests.single.headers['X-Idempotency-Key'],
        metadata.idempotencyKey,
      );
      // Format null diserahkan ke Core; body tidak memaksa pipeline_version.
      expect(client.requests.single.body, <String, Object?>{
        'paper_id': paperId,
      });
    },
  );

  test('Core adapter submits and reads a non-v2 format safely', () async {
    final client = FakeCoreApiClient();
    client.respondWith<Object?>(
      '/v1/reports/generate',
      ApiResult<Object?>.success(<String, Object?>{
        'job_id': jobId,
        'paper_id': paperId,
        'pipeline_version': proseSummaryV1,
        'status': 'queued',
        'idempotency_key': 'report-v2-idempotency-001',
      }),
    );
    client.respondWith<Object?>(
      '/v1/reports/$reportId',
      ApiResult<Object?>.success(<String, Object?>{
        'report_id': reportId,
        'paper_id': paperId,
        'pipeline_version': proseSummaryV1,
        'format_label': 'Prose Summary',
        'markdown_content': '# Prose',
        'signal': <String, Object?>{},
        'rating': 8,
        'generated_at': '2026-08-27T00:00:00Z',
      }),
    );

    final api = CoreReportPipelineApi(client: client);
    final submitted = await api.submit(
      paperId: paperId,
      metadata: metadata,
      pipelineVersion: proseSummaryV1,
    );
    final report = await api.getReport(reportId: reportId, metadata: metadata);

    expect(submitted.isSuccess, isTrue);
    expect(submitted.value?.pipelineVersion, proseSummaryV1);
    expect(client.requests.first.body, <String, Object?>{
      'paper_id': paperId,
      'pipeline_version': proseSummaryV1,
    });
    expect(report.isSuccess, isTrue);
    expect(report.value?.formatLabel, 'Prose Summary');
    expect(report.value?.htmlContent, isNull);
    expect(report.value?.rating, 8);
  });

  test(
    'format list preserves stored report IDs and requests one paper scope',
    () async {
      final client = FakeCoreApiClient();
      client.respondWith<Object?>(
        '/v1/papers/$paperId/report-formats',
        ApiResult<Object?>.success(<String, Object?>{
          'items': <Object?>[
            <String, Object?>{
              'report_id': reportId,
              'pipeline_version': proseSummaryV1,
              'format_label': 'Prose Summary',
              'generated_at': '2026-08-27T00:00:00Z',
            },
          ],
        }),
      );

      final result = await CoreReportPipelineApi(
        client: client,
      ).listFormatsForPaper(paperId: paperId, metadata: metadata);

      expect(result.isSuccess, isTrue);
      expect(result.value?.items.single.reportId, reportId);
      expect(result.value?.items.single.pipelineVersion, proseSummaryV1);
      expect(client.requests.single.path, '/v1/papers/$paperId/report-formats');
    },
  );

  test('library facets cover every category and stored format', () async {
    final client = FakeCoreApiClient()
      ..respondWith<Object?>(
        '/v1/reports/facets',
        ApiResult<Object?>.success(<String, Object?>{
          'categories': <String>['cs.ai', 'cs.cv'],
          'formats': <Object?>[
            <String, Object?>{
              'pipeline_version': proseSummaryV1,
              'format_label': 'Prose Summary',
            },
          ],
        }),
      );

    final result = await CoreReportPipelineApi(
      client: client,
    ).listFacets(metadata: metadata);

    expect(result.isSuccess, isTrue);
    expect(result.value?.categories, <String>['cs.ai', 'cs.cv']);
    expect(result.value?.formats.single.pipelineVersion, proseSummaryV1);
    expect(client.requests.single.path, '/v1/reports/facets');
  });

  test('library query forwards report format as pipeline version', () async {
    final client = FakeCoreApiClient()
      ..respondWith<Object?>(
        '/v1/reports?page_size=25&category=cs.ai&pipeline_version=$proseSummaryV1&sort=newest',
        ApiResult<Object?>.success(<String, Object?>{
          'items': <Object?>[],
          'next_cursor': null,
        }),
      );

    await CoreReportPipelineApi(client: client).listReports(
      metadata: metadata,
      query: const ReportLibraryQuery(
        category: 'cs.ai',
        pipelineVersion: proseSummaryV1,
      ),
    );

    expect(
      client.requests.single.path,
      '/v1/reports?page_size=25&category=cs.ai&pipeline_version=$proseSummaryV1&sort=newest',
    );
  });

  test('Core adapter rejects malformed or non-v2 report data safely', () async {
    final client = FakeCoreApiClient();
    client.respondWith<Object?>(
      '/v1/reports/$reportId',
      ApiResult<Object?>.success(<String, Object?>{
        'report_id': reportId,
        'paper_id': paperId,
        'pipeline_version': 'legacy',
        'markdown_content': '# unsafe',
        'html_content': '<script>unsafe</script>',
        'rendered_html_hash':
            'sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',
        'signal': <String, Object?>{},
        'generated_at': '2026-08-27T00:00:00Z',
      }),
    );

    final result = await CoreReportPipelineApi(
      client: client,
    ).getReport(reportId: reportId, metadata: metadata);

    expect(result.isSuccess, isFalse);
    expect(result.error?.kind, ApiErrorKind.server);
    expect(result.error?.message, isNot(contains('script')));
  });

  test(
    'HTTP transport maps status failures without exposing response body',
    () async {
      final transport = _RecordingTransport(
        const CoreHttpResponse(
          statusCode: 503,
          body: <String, Object?>{'detail': 'secret'},
        ),
      );
      final result = await HttpCoreApiClient(transport: transport)
          .fetch<Object?>(
            const ApiQuery<Object?>(
              path: '/v1/reports/$reportId',
              metadata: metadata,
            ),
          );

      expect(result.isSuccess, isFalse);
      expect(result.error?.kind, ApiErrorKind.server);
      expect(result.error?.message, isNot(contains('secret')));
      expect(transport.requests.single.method, 'GET');
    },
  );
}

class _RecordingTransport implements CoreHttpTransport {
  _RecordingTransport(this.response);

  final CoreHttpResponse response;
  final List<CoreHttpRequest> requests = <CoreHttpRequest>[];

  @override
  Future<CoreHttpResponse> execute(CoreHttpRequest request) async {
    requests.add(request);
    return response;
  }
}
