// Purpose: read durable deferred papers and submit report jobs through Core.
// Boundary: Pending never derives state from the transient Today snapshot.

import 'dart:convert';

import '../../core/api/api_models.dart';
import '../../core/api/core_api_client.dart';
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
  Future<PendingLoadResult> loadPending() => _loadFromEndpoint('/v1/papers?status=deferred&page_size=100');

  @override
  Future<PendingLoadResult> loadProcessing() => _loadFromEndpoint('/v1/papers?status=processing&page_size=100');

  @override
  Future<PendingLoadResult> loadCompleted() => _loadFromEndpoint('/v1/papers?status=report_ready&page_size=100');

  Future<PendingLoadResult> _loadFromEndpoint(String path) async {
    final result = await _client.fetch<Object?>(
      ApiQuery<Object?>(
        path: path,
        metadata: _metadataFactory(),
      ),
    );
    if (!result.isSuccess) {
      return _cache.isNotEmpty
          ? PendingLoadResult.offline(papers: _cache)
          : PendingLoadResult.failure(
              result.error?.message ?? 'Daftar paper belum dapat dimuat dari Core API.',
            );
    }
    try {
      final papers = _papersFromPayload(result.value);
      _cache = List<PendingPaper>.unmodifiable(papers);
      return PendingLoadResult.success(_cache);
    } on FormatException {
      return PendingLoadResult.failure('Daftar paper menerima data yang tidak valid.');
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
      return ReportGenerationOutcome.quota(message: 'Kuota generasi belum tersedia.');
    }
    return ReportGenerationOutcome.failed(
      message: result.error?.message ?? 'Generasi report belum dapat dimulai.',
      retryAllowed: result.error?.kind == ApiErrorKind.server,
    );
  }

  static List<PendingPaper> _papersFromPayload(Object? payload) {
    final value = _objectMap(payload);
    final items = value['items'];
    if (items is! List) throw const FormatException();
    return items.map((item) {
      final paper = _objectMap(item);
      final rawStatus = _requiredString(paper, 'status').toUpperCase();
      final status = switch (rawStatus) {
        'DEFERRED' => PaperStatus.deferred,
        'PROCESSING' => PaperStatus.accepted,
        'REPORT_READY' => PaperStatus.accepted,
        _ => PaperStatus.deferred,
      };
      final timestamp = DateTime.tryParse(_requiredString(paper, 'updated_at')) ?? DateTime.now();
      return PendingPaper(
        paper: DailyPaper(
          id: _requiredString(paper, 'id'),
          title: _requiredString(paper, 'title'),
          authors: _authors(paper['authors']),
          topic: '',
          abstractSnippet:
              _optionalString(paper, 'abstract_id') ??
              _requiredString(paper, 'abstract_en'),
          category: '',
          sourceUrl: _sourceUrl(_requiredString(paper, 'arxiv_id')),
          status: status,
        ),
        deferredAtUtc: timestamp.toUtc(),
        jobId: _optionalString(paper, 'active_job_id'),
        reportId: _optionalString(paper, 'report_id'),
        nextAttemptAt: _optionalDateTime(paper, 'next_attempt_at'),
      );
    }).toList(growable: false);
  }

  static Map<String, Object?> _objectMap(Object? value) {
    if (value is! Map) throw const FormatException();
    return Map<String, Object?>.from(value.cast<String, Object?>());
  }

  static String _requiredString(Map<String, Object?> value, String key) {
    final item = value[key];
    if (item is! String || item.trim().isEmpty) throw const FormatException();
    return item.trim();
  }

  static String? _optionalString(Map<String, Object?> value, String key) {
    final item = value[key];
    if (item == null) return null;
    return _requiredString(value, key);
  }

  static DateTime? _optionalDateTime(Map<String, Object?> value, String key) {
    final item = value[key];
    if (item == null || item is! String) return null;
    return DateTime.tryParse(item);
  }

  static String _authors(Object? value) {
    if (value is String) {
      final trimmed = value.trim();
      if (trimmed.startsWith('[') && trimmed.endsWith(']')) {
        try {
          final decoded = jsonDecode(trimmed);
          if (decoded is List) {
            return decoded
                .map((item) => item?.toString().trim() ?? '')
                .where((item) => item.isNotEmpty)
                .join(', ');
          }
        } catch (_) {}
      }
      return trimmed;
    }
    if (value is! List) throw const FormatException();
    final items = value
        .map((item) => item?.toString().trim() ?? '')
        .where((item) => item.isNotEmpty)
        .toList();
    if (items.length > 3 && items.first == '[' && (items.contains('"') || items.contains("'"))) {
      try {
        final decoded = jsonDecode(items.join(''));
        if (decoded is List) {
          return decoded
              .map((item) => item?.toString().trim() ?? '')
              .where((item) => item.isNotEmpty)
              .join(', ');
        }
      } catch (_) {}
    }
    return items.join(', ');
  }

  static String _sourceUrl(String arxivId) => arxivId.startsWith('http')
      ? arxivId
      : 'https://arxiv.org/abs/$arxivId';
}
