// Purpose: membaca paper tertunda yang durable dan mengirim job laporan melalui Core.
// Pending tidak pernah menurunkan state dari snapshot Today yang transien.

import '../../core/api/api_models.dart';
import '../../core/api/core_api_client.dart';
import '../../core/api/json_codec.dart';
import '../../core/api/request_ids.dart';
import '../report_pipeline/report_pipeline_api.dart';
import '../today/today_models.dart';
import 'pending_models.dart';

class CorePendingRepository implements PendingRepository {
  CorePendingRepository({
    required CoreApiClient client,
    required ReportPipelineApi reportApi,
    required ReportRequestMetadataFactory metadataFactory,
  }) : _client = client,
       _reportApi = reportApi,
       _metadataFactory = metadataFactory;

  final CoreApiClient _client;
  final ReportPipelineApi _reportApi;
  final ReportRequestMetadataFactory _metadataFactory;
  List<PendingPaper> _cache = const <PendingPaper>[];

  @override
  Future<PendingLoadResult> loadPending() =>
      _loadFromEndpoint('/v1/papers?status=deferred&page_size=100');

  @override
  Future<PendingLoadResult> loadProcessing() =>
      _loadFromEndpoint('/v1/papers?status=processing&page_size=100');

  @override
  Future<PendingLoadResult> loadCompleted() =>
      _loadFromEndpoint('/v1/papers?status=report_ready&page_size=100');

  @override
  Future<PendingLoadResult> loadFailed() =>
      _loadFromEndpoint('/v1/papers?status=report_failed&page_size=100');

  Future<PendingLoadResult> _loadFromEndpoint(String path) async {
    final result = await _client.fetch<Object?>(
      ApiQuery<Object?>(path: path, metadata: _metadataFactory()),
    );
    if (!result.isSuccess) {
      return _cache.isNotEmpty
          ? PendingLoadResult.offline(papers: _cache)
          : PendingLoadResult.failure(
              result.error?.message ??
                  'Daftar paper belum dapat dimuat dari Core API.',
            );
    }
    try {
      final papers = _papersFromPayload(result.value);
      _cache = List<PendingPaper>.unmodifiable(papers);
      return PendingLoadResult.success(_cache);
    } on FormatException {
      return PendingLoadResult.failure(
        'Daftar paper menerima data yang tidak valid.',
      );
    }
  }

  @override
  Future<ReportGenerationOutcome> generateReport({
    required String paperId,
  }) async {
    final result = await _reportApi.submit(
      paperId: paperId,
      metadata: _metadataFactory(
        idempotencyKey: newIdempotencyKey('report-v2'),
      ),
    );
    if (result.isSuccess && result.value != null) {
      return ReportGenerationOutcome.processing(jobId: result.value!.jobId);
    }
    if (result.error?.statusCode == 429) {
      return ReportGenerationOutcome.quota(
        message: 'Kuota generasi belum tersedia.',
      );
    }
    return ReportGenerationOutcome.failed(
      message: result.error?.message ?? 'Generasi report belum dapat dimulai.',
      retryAllowed: result.error?.kind == ApiErrorKind.server,
    );
  }

  static List<PendingPaper> _papersFromPayload(Object? payload) {
    final value = requireJsonObject(payload);
    final items = value['items'];
    if (items is! List) throw const FormatException();
    return items
        .map((item) {
          final paper = requireJsonObject(item);
          final rawStatus = requireJsonString(paper, 'status').toUpperCase();
          final status = switch (rawStatus) {
            'DEFERRED' => PaperStatus.deferred,
            'PROCESSING' => PaperStatus.accepted,
            'REPORT_READY' => PaperStatus.accepted,
            'REPORT_FAILED' => PaperStatus.rejected,
            _ => PaperStatus.deferred,
          };
          final timestamp = requireJsonDateTimeUtc(paper, 'updated_at');
          return PendingPaper(
            paper: DailyPaper(
              id: requireJsonString(paper, 'id'),
              title: requireJsonString(paper, 'title'),
              authors: _authors(paper['authors']),
              topic: '',
              abstractSnippet:
                  requireJsonStringOrNull(paper, 'abstract_id') ??
                  requireJsonString(paper, 'abstract_en'),
              category: '',
              sourceUrl: _sourceUrl(requireJsonString(paper, 'arxiv_id')),
              status: status,
            ),
            deferredAtUtc: timestamp.toUtc(),
            jobId: requireJsonStringOrNull(paper, 'active_job_id'),
            reportId: requireJsonStringOrNull(paper, 'report_id'),
            nextAttemptAt: readJsonDateTimeUtc(paper, 'next_attempt_at'),
            reportFailed: rawStatus == 'REPORT_FAILED',
          );
        })
        .toList(growable: false);
  }

  static String _authors(Object? value) =>
      requireJsonStringList(value).join(', ');

  static String _sourceUrl(String arxivId) =>
      arxivId.startsWith('http') ? arxivId : 'https://arxiv.org/abs/$arxivId';
}
