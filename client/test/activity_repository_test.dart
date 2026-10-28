// Tujuan: menguji isolasi status, respons paralel, dan pagination Activity.

import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/features/pending/core_pending_repository.dart';
import 'package:cortex_research_client/features/pending/pending_models.dart';
import 'package:cortex_research_client/features/pending/pending_view_model.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_api.dart';
import 'package:cortex_research_client/features/today/today_models.dart';
import 'support/fake_core_api_client.dart';

void main() {
  test('100 failed papers use one listing request and safe metadata', () async {
    final items = List<Object?>.generate(
      100,
      (index) => <String, Object?>{
        ..._paperPayload('failed-$index', 'REPORT_FAILED'),
        if (index > 0) 'active_job_id': 'job-$index',
        if (index > 0) 'failure_code': 'PROVIDER_TIMEOUT',
        if (index > 0) 'pipeline_version': 'prose_summary_v1',
      },
    );
    final client = FakeCoreApiClient()
      ..respondWith<Object?>(_path('report_failed'), _page(items));
    final result = await _coreRepository(client).loadFailed();
    expect(result.papers, hasLength(100));
    expect(client.requests, hasLength(1));
    expect(result.papers.first.jobId, isNull);
    expect(result.papers.first.failureReason, isNull);
    expect(
      result.papers.last.failureReason,
      'The AI step took too long and stopped.',
    );
    expect(result.papers.last.formatLabel, 'Prose Summary');
  });

  test(
    'assigns parallel status results when responses complete in reverse',
    () async {
      final repository = _DelayedPendingRepository();
      final viewModel = PendingViewModel(repository: repository);
      final refresh = viewModel.refresh();

      repository.failed.complete(
        PendingLoadResult.success(<PendingPaper>[_pendingPaper('failed-item')]),
      );
      repository.completed.complete(
        PendingLoadResult.success(<PendingPaper>[
          _pendingPaper('completed-item'),
        ]),
      );
      repository.processing.complete(
        PendingLoadResult.failure('Processing endpoint unavailable.'),
      );
      repository.deferred.complete(
        PendingLoadResult.success(<PendingPaper>[
          _pendingPaper('deferred-item'),
        ]),
      );
      await refresh;

      expect(viewModel.state.deferredPapers.single.paper.id, 'deferred-item');
      expect(viewModel.state.processingPapers, isEmpty);
      expect(viewModel.state.processingSyncState, PendingSyncState.failure);
      expect(
        viewModel.state.processingMessage,
        'Processing endpoint unavailable.',
      );
      expect(viewModel.state.completedPapers, isEmpty);
      expect(viewModel.state.failedPapers.single.paper.id, 'failed-item');
      viewModel.dispose();
    },
  );

  test('a failed status uses only that status cache', () async {
    final client = FakeCoreApiClient()
      ..respondWith<Object?>(
        _path('deferred'),
        _page(<Object?>[_paperPayload('deferred-cache', 'DEFERRED')]),
      )
      ..respondWith<Object?>(
        _path('processing'),
        _page(<Object?>[_paperPayload('processing-cache', 'PROCESSING')]),
      );
    final repository = _coreRepository(client);

    await repository.loadPending();
    await repository.loadProcessing();
    client.respondWith<Object?>(
      _path('deferred'),
      ApiResult<Object?>.failure(ApiError.fromStatusCode(503)),
    );
    final failedRefresh = await repository.loadPending();

    expect(failedRefresh.syncState, PendingSyncState.offline);
    expect(failedRefresh.papers.map((item) => item.paper.id), <String>[
      'deferred-cache',
    ]);
  });

  test('loads and appends the next page for one Activity status', () async {
    final client = FakeCoreApiClient()
      ..respondWith<Object?>(
        _path('deferred'),
        _page(<Object?>[
          _paperPayload('page-one', 'DEFERRED', day: '13'),
        ], nextCursor: 'next-page'),
      )
      ..respondWith<Object?>(
        _path('deferred', cursor: 'next-page'),
        _page(<Object?>[_paperPayload('page-two', 'DEFERRED', day: '14')]),
      )
      ..respondWith<Object?>(_path('processing'), _page(const <Object?>[]))
      ..respondWith<Object?>(_path('report_ready'), _page(const <Object?>[]))
      ..respondWith<Object?>(_path('report_failed'), _page(const <Object?>[]));
    final viewModel = PendingViewModel(repository: _coreRepository(client));

    await viewModel.refresh();
    expect(viewModel.state.deferredCursor, 'next-page');
    await viewModel.loadMore(PendingTab.deferred);

    expect(
      viewModel.state.deferredPapers.map((item) => item.paper.id),
      <String>['page-two', 'page-one'],
    );
    expect(viewModel.state.deferredCursor, isNull);
    expect(viewModel.state.processingPapers, isEmpty);
    expect(client.requests.last.path, _path('deferred', cursor: 'next-page'));
    viewModel.dispose();
  });
  for (final status in [
    'queued',
    'running',
    'retryable',
    'succeeded',
    'failed',
  ]) {
    test(
      'job tracking maps canonical $status through the production API',
      () async {
        const job = '33333333-3333-3333-3333-333333333333';
        final client = FakeCoreApiClient()
          ..respondWith<Object?>(
            '/v1/reports/jobs/$job',
            ApiResult<Object?>.success({
              'job_id': job,
              'paper_id': '44444444-4444-4444-4444-444444444444',
              'pipeline_version': 'html_single_paper_v2',
              'status': status,
              'report_id': null,
              'failure_code': null,
              'error_reason': null,
              'paper_title': null,
              'updated_at': '2026-10-28T00:00:00Z',
            }),
          );
        final outcome = await _coreRepository(client).loadJobStatus(job);
        expect(outcome, isNotNull);
        expect(
          outcome!.state,
          status == 'succeeded'
              ? ReportGenerationState.ready
              : status == 'failed'
              ? ReportGenerationState.failed
              : ReportGenerationState.processing,
        );
        expect(client.requests, hasLength(1));
      },
    );
  }
}

/// Membuat metadata paper minimal yang diterima adapter repository produksi.
Map<String, Object?> _paperPayload(
  String id,
  String status, {
  String day = '13',
}) => <String, Object?>{
  'id': id,
  'arxiv_id': '2601.00001',
  'title': id,
  'authors': <String>['Activity test author'],
  'abstract_en': 'Activity test abstract',
  'status': status,
  'updated_at': '2026-10-${day}T10:00:00Z',
};

/// Membungkus isi dan cursor menjadi respons halaman API.
ApiResult<Object?> _page(List<Object?> items, {String? nextCursor}) =>
    ApiResult<Object?>.success(<String, Object?>{
      'items': items,
      'next_cursor': nextCursor,
    });

/// Membentuk path endpoint status Activity beserta cursor opsional.
String _path(String status, {String? cursor}) {
  final query = <String, String>{'status': status, 'page_size': '100'};
  if (cursor != null) query['cursor'] = cursor;
  return Uri(path: '/v1/papers', queryParameters: query).toString();
}

/// Membuat repository production adapter dengan metadata uji yang tetap.
CorePendingRepository _coreRepository(FakeCoreApiClient client) =>
    CorePendingRepository(
      client: client,
      reportApi: CoreReportPipelineApi(client: client),
      metadataFactory: ({String? idempotencyKey}) => ApiRequestMetadata(
        correlationId: 'activity-test',
        idempotencyKey: idempotencyKey,
      ),
    );

/// Repository uji yang menyelesaikan empat status secara independen.
class _DelayedPendingRepository implements PendingRepository {
  final Completer<PendingLoadResult> deferred = Completer<PendingLoadResult>();
  final Completer<PendingLoadResult> processing =
      Completer<PendingLoadResult>();
  final Completer<PendingLoadResult> completed = Completer<PendingLoadResult>();
  final Completer<PendingLoadResult> failed = Completer<PendingLoadResult>();

  @override
  Future<PendingLoadResult> loadPending({String? cursor}) => deferred.future;

  @override
  Future<PendingLoadResult> loadProcessing({String? cursor}) =>
      processing.future;

  @override
  Future<PendingLoadResult> loadCompleted({String? cursor}) => completed.future;

  @override
  Future<PendingLoadResult> loadFailed({String? cursor}) => failed.future;

  @override
  Future<ReportGenerationOutcome> generateReport({required String paperId}) =>
      Future<ReportGenerationOutcome>.value(
        ReportGenerationOutcome.ready(jobId: 'activity-test-job'),
      );
}

/// Membuat paper Activity ringkas untuk memeriksa pemisahan kelompok.
PendingPaper _pendingPaper(String id) => PendingPaper(
  paper: DailyPaper(
    id: id,
    title: id,
    authors: 'Activity test author',
    topic: '',
    abstractSnippet: '',
    category: '',
    sourceUrl: 'https://arxiv.org/abs/2601.00001',
    status: PaperStatus.deferred,
  ),
  deferredAtUtc: DateTime.utc(2026, 10, 13),
);
