// Purpose: membaca paper tertunda yang durable dan mengirim job laporan melalui Core.
// Pending tidak pernah menurunkan state dari snapshot Today yang transien.

import '../../core/api/api_models.dart';
import '../../core/api/core_api_client.dart';
import '../../core/api/json_codec.dart';
import '../../core/api/request_ids.dart';
import '../report_pipeline/report_pipeline_api.dart';
import '../report_pipeline/report_pipeline_models.dart' as reports;
import '../today/today_models.dart';
import 'pending_models.dart';

class CorePendingRepository
    implements PendingRepository, PendingJobTrackingRepository {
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
  final Map<String, List<PendingPaper>> _cacheByStatus =
      <String, List<PendingPaper>>{};

  @override
  Future<PendingLoadResult> loadPending({String? cursor}) =>
      _loadFromEndpoint('deferred', cursor: cursor);

  @override
  Future<PendingLoadResult> loadProcessing({String? cursor}) =>
      _loadFromEndpoint('processing', cursor: cursor);

  @override
  Future<PendingLoadResult> loadCompleted({String? cursor}) =>
      _loadFromEndpoint('report_ready', cursor: cursor);

  @override
  Future<PendingLoadResult> loadFailed({String? cursor}) =>
      _loadFromEndpoint('report_failed', cursor: cursor);

  Future<PendingLoadResult> _loadFromEndpoint(
    String status, {
    String? cursor,
  }) async {
    final query = <String, String>{'status': status, 'page_size': '100'};
    if (cursor != null && cursor.isNotEmpty) query['cursor'] = cursor;
    final path = Uri(path: '/v1/papers', queryParameters: query).toString();
    final result = await _client.fetch<Object?>(
      ApiQuery<Object?>(path: path, metadata: _metadataFactory()),
    );
    if (!result.isSuccess) {
      final cached = _cacheByStatus[status] ?? const <PendingPaper>[];
      if (cursor != null) {
        return PendingLoadResult.offline(
          papers: const <PendingPaper>[],
          message:
              result.error?.message ?? 'Activity page could not be loaded.',
        );
      }
      return cached.isNotEmpty
          ? PendingLoadResult.offline(papers: cached)
          : PendingLoadResult.failure(
              result.error?.message ??
                  'Daftar paper belum dapat dimuat dari Core API.',
            );
    }
    try {
      final page = _pageFromPayload(result.value);
      final papers = page.papers;
      final cached = cursor == null
          ? papers
          : <PendingPaper>[...?_cacheByStatus[status], ...papers];
      final immutable = List<PendingPaper>.unmodifiable(cached);
      _cacheByStatus[status] = immutable;
      return PendingLoadResult.success(papers, nextCursor: page.nextCursor);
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

  /// Memetakan status job kanonik tanpa menyimpulkan selesai dari daftar berhalaman.
  @override
  Future<ReportGenerationOutcome?> loadJobStatus(String jobId) async {
    final result = await _reportApi.getStatus(
      jobId: jobId,
      metadata: _metadataFactory(),
    );
    final value = result.value;
    if (!result.isSuccess || value == null) return null;
    return switch (value.status) {
      reports.ReportGenerationStatus.succeeded => ReportGenerationOutcome.ready(
        jobId: jobId,
      ),
      reports.ReportGenerationStatus.failed => ReportGenerationOutcome.failed(
        message: 'Report generation failed.',
        retryAllowed: value.canRetryNow ?? false,
      ),
      _ => ReportGenerationOutcome.processing(jobId: jobId),
    };
  }

  static ({List<PendingPaper> papers, String? nextCursor}) _pageFromPayload(
    Object? payload,
  ) {
    final value = requireJsonObject(payload);
    final items = value['items'];
    final nextCursor = value['next_cursor'];
    if (items is! List || (nextCursor != null && nextCursor is! String)) {
      throw const FormatException();
    }
    final papers = items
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
              category: requireJsonStringOrNull(paper, 'category_name') ?? '',
              sourceUrl: _sourceUrl(requireJsonString(paper, 'arxiv_id')),
              status: status,
            ),
            deferredAtUtc: timestamp.toUtc(),
            jobId: requireJsonStringOrNull(paper, 'active_job_id'),
            reportId: requireJsonStringOrNull(paper, 'report_id'),
            nextAttemptAt: readJsonDateTimeUtc(paper, 'next_attempt_at'),
            reportFailed: rawStatus == 'REPORT_FAILED',
            failureReason: PendingPaper.safeFailureReason(
              failureCode: requireJsonStringOrNull(paper, 'failure_code'),
            ),
            pipelineVersion: requireJsonStringOrNull(paper, 'pipeline_version'),
            formatLabel:
                requireJsonStringOrNull(paper, 'format_label') ??
                reports.reportFormatLabels[paper['pipeline_version']],
          );
        })
        .toList(growable: false);
    return (papers: papers, nextCursor: nextCursor as String?);
  }

  static String _authors(Object? value) =>
      requireJsonStringList(value).join(', ');

  static String _sourceUrl(String arxivId) =>
      arxivId.startsWith('http') ? arxivId : 'https://arxiv.org/abs/$arxivId';
}
