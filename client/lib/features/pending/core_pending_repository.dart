// Purpose: read durable deferred papers and submit report jobs through Core.
// Boundary: Pending never derives state from the transient Today snapshot.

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
  Future<PendingLoadResult> loadPending() async {
    final result = await _client.fetch<Object?>(
      ApiQuery<Object?>(
        path: '/v1/papers?status=deferred&page_size=100',
        metadata: _metadataFactory(),
      ),
    );
    if (!result.isSuccess) {
      return _cache.isNotEmpty
          ? PendingLoadResult.offline(papers: _cache)
          : PendingLoadResult.failure(
              result.error?.message ?? 'Pending belum dapat dimuat dari Core API.',
            );
    }
    try {
      final papers = _pendingFromPayload(result.value);
      _cache = List<PendingPaper>.unmodifiable(papers);
      return PendingLoadResult.success(_cache);
    } on FormatException {
      return PendingLoadResult.failure('Pending menerima data yang tidak valid.');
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

  static List<PendingPaper> _pendingFromPayload(Object? payload) {
    final value = _objectMap(payload);
    final items = value['items'];
    if (items is! List) throw const FormatException();
    return items.map((item) {
      final paper = _objectMap(item);
      final status = _requiredString(paper, 'status').toUpperCase();
      if (status != 'DEFERRED') throw const FormatException();
      final timestamp = DateTime.tryParse(_requiredString(paper, 'updated_at'));
      if (timestamp == null) throw const FormatException();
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
          status: PaperStatus.deferred,
        ),
        deferredAtUtc: timestamp.toUtc(),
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

  static String _authors(Object? value) {
    if (value is! List || value.any((item) => item is! String)) {
      throw const FormatException();
    }
    return value.cast<String>().where((item) => item.trim().isNotEmpty).join(', ');
  }

  static String _sourceUrl(String arxivId) => arxivId.startsWith('http')
      ? arxivId
      : 'https://arxiv.org/abs/$arxivId';
}
