// Purpose: adapt stable Batch 6 Core endpoints to safe, versioned client DTOs.
// Security boundary: only allowlisted v2 fields are decoded; malformed or
// unexpected payloads become a generic safe error rather than UI data.

import '../../core/api/api_models.dart';
import '../../core/api/core_api_client.dart';
import 'report_pipeline_models.dart';

typedef ReportRequestMetadataFactory =
    ApiRequestMetadata Function({String? idempotencyKey});

abstract interface class ReportPipelineApi {
  Future<ApiResult<ReportGenerationSubmission>> submit({
    required String paperId,
    required ApiRequestMetadata metadata,
  });

  Future<ApiResult<ReportGenerationState>> getStatus({
    required String jobId,
    required ApiRequestMetadata metadata,
  });

  Future<ApiResult<ReportGenerationState>> retry({
    required String jobId,
    required ApiRequestMetadata metadata,
  });

  Future<ApiResult<ReportArtifactRead>> getReport({
    required String reportId,
    required ApiRequestMetadata metadata,
  });
}

abstract interface class ReportLibraryApi {
  Future<ApiResult<ReportLibraryPage>> listReports({
    required ApiRequestMetadata metadata,
    String? cursor,
    int pageSize = 25,
    ReportLibraryQuery query = const ReportLibraryQuery(),
  });

  Future<ApiResult<int>> rateReport({
    required String reportId,
    required int rating,
    required ApiRequestMetadata metadata,
  });

  Future<ApiResult<void>> deleteReport({
    required String reportId,
    required ApiRequestMetadata metadata,
  });
}

class ReportLibraryQuery {
  const ReportLibraryQuery({
    this.keyword,
    this.category,
    this.contributionType,
    this.minimumRating,
    this.generatedFrom,
    this.generatedTo,
  });

  final String? keyword;
  final String? category;
  final String? contributionType;
  final int? minimumRating;
  final DateTime? generatedFrom;
  final DateTime? generatedTo;
}

class CoreReportPipelineApi implements ReportPipelineApi, ReportLibraryApi {
  CoreReportPipelineApi({required CoreApiClient client}) : _client = client;

  final CoreApiClient _client;

  @override
  Future<ApiResult<ReportGenerationSubmission>> submit({
    required String paperId,
    required ApiRequestMetadata metadata,
  }) async {
    if (!_isUuid(paperId) ||
        !_hasValidIdempotencyKey(metadata.idempotencyKey)) {
      return ApiResult<ReportGenerationSubmission>.failure(
        ApiError.fromStatusCode(422),
      );
    }
    final result = await _client.send<Object?>(
      ApiCommand<Object?>(
        path: '/v1/reports/generate',
        metadata: metadata,
        body: <String, Object?>{
          'paper_id': paperId,
          'pipeline_version': htmlSinglePaperV2,
        },
      ),
    );
    return _decode(result, _submissionFromJson);
  }

  @override
  Future<ApiResult<ReportGenerationState>> getStatus({
    required String jobId,
    required ApiRequestMetadata metadata,
  }) async {
    if (!_isUuid(jobId)) return _validationFailure<ReportGenerationState>();
    final result = await _client.fetch<Object?>(
      ApiQuery<Object?>(path: '/v1/reports/jobs/$jobId', metadata: metadata),
    );
    return _decode(result, _statusFromJson);
  }

  @override
  Future<ApiResult<ReportGenerationState>> retry({
    required String jobId,
    required ApiRequestMetadata metadata,
  }) async {
    if (!_isUuid(jobId)) return _validationFailure<ReportGenerationState>();
    final result = await _client.send<Object?>(
      ApiCommand<Object?>(
        method: 'POST',
        path: '/v1/reports/jobs/$jobId/retry',
        metadata: metadata,
      ),
    );
    return _decode(result, _statusFromJson);
  }

  @override
  Future<ApiResult<ReportArtifactRead>> getReport({
    required String reportId,
    required ApiRequestMetadata metadata,
  }) async {
    if (!_isUuid(reportId)) return _validationFailure<ReportArtifactRead>();
    final result = await _client.fetch<Object?>(
      ApiQuery<Object?>(path: '/v1/reports/$reportId', metadata: metadata),
    );
    return _decode(result, _reportFromJson);
  }

  @override
  Future<ApiResult<ReportLibraryPage>> listReports({
    required ApiRequestMetadata metadata,
    String? cursor,
    int pageSize = 25,
    ReportLibraryQuery query = const ReportLibraryQuery(),
  }) async {
    if (pageSize < 1 || pageSize > 100) {
      return _validationFailure<ReportLibraryPage>();
    }
    final queryParameters = <String, String>{'page_size': '$pageSize'};
    if (cursor != null && cursor.trim().isNotEmpty) {
      queryParameters['cursor'] = cursor.trim();
    }
    _putText(queryParameters, 'keyword', query.keyword);
    _putText(queryParameters, 'category', query.category);
    _putText(queryParameters, 'contribution_type', query.contributionType);
    if (query.minimumRating != null) {
      if (query.minimumRating! < 1 || query.minimumRating! > 10) {
        return _validationFailure<ReportLibraryPage>();
      }
      queryParameters['min_rating'] = '${query.minimumRating}';
    }
    _putTimestamp(queryParameters, 'generated_from', query.generatedFrom);
    _putTimestamp(queryParameters, 'generated_to', query.generatedTo);
    final queryString = Uri(queryParameters: queryParameters).query;
    final result = await _client.fetch<Object?>(
      ApiQuery<Object?>(path: '/v1/reports?$queryString', metadata: metadata),
    );
    return _decode(result, _libraryPageFromJson);
  }

  @override
  Future<ApiResult<int>> rateReport({
    required String reportId,
    required int rating,
    required ApiRequestMetadata metadata,
  }) async {
    if (!_isUuid(reportId) || rating < 1 || rating > 10) {
      return _validationFailure<int>();
    }
    final result = await _client.send<Object?>(
      ApiCommand<Object?>(
        method: 'PUT',
        path: '/v1/reports/$reportId/rating?score=$rating',
        metadata: metadata,
      ),
    );
    if (!result.isSuccess) return ApiResult<int>.failure(result.error!);
    try {
      final value = _objectMap(result.value);
      final score = value['score'];
      if (score is! int || score != rating) throw const FormatException();
      return ApiResult<int>.success(score);
    } on FormatException {
      return _validationFailure<int>();
    }
  }

  @override
  Future<ApiResult<void>> deleteReport({
    required String reportId,
    required ApiRequestMetadata metadata,
  }) async {
    if (!_isUuid(reportId)) return _validationFailure<void>();
    final result = await _client.send<Object?>(
      ApiCommand<Object?>(
        method: 'DELETE',
        path: '/v1/reports/$reportId',
        metadata: metadata,
      ),
    );
    return result.isSuccess
        ? ApiResult<void>.success(null)
        : ApiResult<void>.failure(result.error!);
  }

  ApiResult<T> _decode<T>(
    ApiResult<Object?> result,
    T Function(Map<String, Object?> value) decoder,
  ) {
    if (!result.isSuccess) return ApiResult<T>.failure(result.error!);
    try {
      return ApiResult<T>.success(decoder(_objectMap(result.value)));
    } on FormatException {
      return ApiResult<T>.failure(ApiError.fromStatusCode(500));
    }
  }
}

class FakeReportPipelineApi implements ReportPipelineApi, ReportLibraryApi {
  FakeReportPipelineApi({
    this.submitHandler,
    this.statusHandler,
    this.retryHandler,
    this.reportHandler,
    this.libraryHandler,
  });

  final Future<ApiResult<ReportGenerationSubmission>> Function(
    String paperId,
    ApiRequestMetadata metadata,
  )?
  submitHandler;
  final Future<ApiResult<ReportGenerationState>> Function(
    String jobId,
    ApiRequestMetadata metadata,
  )?
  statusHandler;
  final Future<ApiResult<ReportGenerationState>> Function(
    String jobId,
    ApiRequestMetadata metadata,
  )?
  retryHandler;
  final Future<ApiResult<ReportArtifactRead>> Function(
    String reportId,
    ApiRequestMetadata metadata,
  )?
  reportHandler;
  final Future<ApiResult<ReportLibraryPage>> Function(
    ApiRequestMetadata metadata,
    String? cursor,
    int pageSize,
  )?
  libraryHandler;

  final List<String> submittedPaperIds = <String>[];
  final List<String> polledJobIds = <String>[];
  final List<String> retriedJobIds = <String>[];
  final List<String> readReportIds = <String>[];
  final List<String?> listedCursors = <String?>[];

  @override
  Future<ApiResult<ReportGenerationSubmission>> submit({
    required String paperId,
    required ApiRequestMetadata metadata,
  }) async {
    submittedPaperIds.add(paperId);
    if (submitHandler != null) return submitHandler!(paperId, metadata);
    return ApiResult<ReportGenerationSubmission>.failure(
      ApiError.fromStatusCode(503),
    );
  }

  @override
  Future<ApiResult<ReportGenerationState>> getStatus({
    required String jobId,
    required ApiRequestMetadata metadata,
  }) async {
    polledJobIds.add(jobId);
    if (statusHandler != null) return statusHandler!(jobId, metadata);
    return ApiResult<ReportGenerationState>.failure(
      ApiError.fromStatusCode(503),
    );
  }

  @override
  Future<ApiResult<ReportGenerationState>> retry({
    required String jobId,
    required ApiRequestMetadata metadata,
  }) async {
    retriedJobIds.add(jobId);
    if (retryHandler != null) return retryHandler!(jobId, metadata);
    return ApiResult<ReportGenerationState>.failure(
      ApiError.fromStatusCode(503),
    );
  }

  @override
  Future<ApiResult<ReportArtifactRead>> getReport({
    required String reportId,
    required ApiRequestMetadata metadata,
  }) async {
    readReportIds.add(reportId);
    if (reportHandler != null) return reportHandler!(reportId, metadata);
    return ApiResult<ReportArtifactRead>.failure(ApiError.fromStatusCode(503));
  }

  @override
  Future<ApiResult<ReportLibraryPage>> listReports({
    required ApiRequestMetadata metadata,
    String? cursor,
    int pageSize = 25,
    ReportLibraryQuery query = const ReportLibraryQuery(),
  }) async {
    listedCursors.add(cursor);
    if (libraryHandler != null) {
      return libraryHandler!(metadata, cursor, pageSize);
    }
    return ApiResult<ReportLibraryPage>.failure(ApiError.fromStatusCode(503));
  }

  @override
  Future<ApiResult<int>> rateReport({
    required String reportId,
    required int rating,
    required ApiRequestMetadata metadata,
  }) async => ApiResult<int>.failure(ApiError.fromStatusCode(503));

  @override
  Future<ApiResult<void>> deleteReport({
    required String reportId,
    required ApiRequestMetadata metadata,
  }) async => ApiResult<void>.failure(ApiError.fromStatusCode(503));
}

ApiResult<T> _validationFailure<T>() =>
    ApiResult<T>.failure(ApiError.fromStatusCode(422));

ReportGenerationSubmission _submissionFromJson(Map<String, Object?> value) {
  final pipelineVersion = _requiredString(value, 'pipeline_version');
  if (pipelineVersion != htmlSinglePaperV2) throw const FormatException();
  return ReportGenerationSubmission(
    jobId: _uuid(value, 'job_id'),
    paperId: _uuid(value, 'paper_id'),
    pipelineVersion: pipelineVersion,
    status: _status(value),
  );
}

ReportGenerationState _statusFromJson(Map<String, Object?> value) {
  final pipelineVersion = _requiredString(value, 'pipeline_version');
  if (pipelineVersion != htmlSinglePaperV2) throw const FormatException();
  final reportId = _optionalUuid(value, 'report_id');
  final failureCode = _optionalString(value, 'failure_code');
  final nextAttemptAt = _optionalTimestamp(value, 'next_attempt_at');
  final attemptsToday = value['attempts_today'] is int ? value['attempts_today'] as int : null;
  final maxAttemptsPerDay = value['max_attempts_per_day'] is int ? value['max_attempts_per_day'] as int : null;
  final canRetryNow = value['can_retry_now'] is bool ? value['can_retry_now'] as bool : null;
  final errorReason = _optionalString(value, 'error_reason');
  final paperTitle = _optionalString(value, 'paper_title');
  final rawAuthors = value['paper_authors'];
  final paperAuthors = rawAuthors is List
      ? rawAuthors.map((e) => e.toString()).toList(growable: false)
      : const <String>[];

  return ReportGenerationState(
    jobId: _uuid(value, 'job_id'),
    paperId: _uuid(value, 'paper_id'),
    pipelineVersion: pipelineVersion,
    status: _status(value),
    reportId: reportId,
    failureCode: failureCode,
    nextAttemptAt: nextAttemptAt,
    attemptsToday: attemptsToday,
    maxAttemptsPerDay: maxAttemptsPerDay,
    canRetryNow: canRetryNow,
    errorReason: errorReason,
    updatedAt: _timestamp(value, 'updated_at'),
    paperTitle: paperTitle,
    paperAuthors: paperAuthors,
  );
}

ReportArtifactRead _reportFromJson(Map<String, Object?> value) {
  final pipelineVersion = _requiredString(value, 'pipeline_version');
  final hash = _requiredString(value, 'rendered_html_hash');
  if (pipelineVersion != htmlSinglePaperV2 ||
      !RegExp(r'^sha256:[0-9a-f]{64}$').hasMatch(hash)) {
    throw const FormatException();
  }
  return ReportArtifactRead(
    reportId: _uuid(value, 'report_id'),
    paperId: _uuid(value, 'paper_id'),
    pipelineVersion: pipelineVersion,
    markdownContent: _requiredString(value, 'markdown_content'),
    htmlContent: _requiredString(value, 'html_content'),
    renderedHtmlHash: hash,
    signal: _objectMap(value['signal']),
    generatedAt: _timestamp(value, 'generated_at'),
  );
}

ReportLibraryPage _libraryPageFromJson(Map<String, Object?> value) {
  final rawItems = value['items'];
  if (rawItems is! List) throw const FormatException();
  final items = rawItems
      .map((item) => _libraryItemFromJson(_objectMap(item)))
      .toList(growable: false);
  return ReportLibraryPage(
    items: items,
    nextCursor: _optionalString(value, 'next_cursor'),
  );
}

ReportLibraryItem _libraryItemFromJson(Map<String, Object?> value) {
  final signalRefs = value['signal_refs'];
  return ReportLibraryItem(
    reportId: _uuid(value, 'id'),
    paperId: _uuid(value, 'paper_id'),
    status: _requiredString(value, 'status'),
    markdownContent: _requiredString(value, 'content_markdown'),
    signalRefs: signalRefs is List
        ? signalRefs.map((item) => '$item').toList(growable: false)
        : const <String>[],
    generatedAt: _timestamp(value, 'generated_at'),
    version: value['version'] is int ? value['version'] as int : 1,
    title: _optionalString(value, 'title'),
    authors: _stringList(value, 'authors'),
    categories: _stringList(value, 'categories'),
    relevanceTags: _stringList(value, 'relevance_tags'),
    contributionTypes: _stringList(value, 'contribution_types'),
    rating: value['rating'] is int ? value['rating'] as int : null,
  );
}

void _putText(Map<String, String> values, String key, String? value) {
  final normalized = value?.trim();
  if (normalized != null && normalized.isNotEmpty) values[key] = normalized;
}

void _putTimestamp(Map<String, String> values, String key, DateTime? value) {
  if (value != null) values[key] = value.toUtc().toIso8601String();
}

Map<String, Object?> _objectMap(Object? value) {
  if (value is! Map) throw const FormatException();
  return value.map((key, mapValue) => MapEntry('$key', mapValue));
}

List<String> _stringList(Map<String, Object?> value, String key) {
  final raw = value[key];
  if (raw is! List) return const <String>[];
  return raw
      .map((item) => '$item'.trim())
      .where((item) => item.isNotEmpty)
      .toList(growable: false);
}

String _requiredString(Map<String, Object?> value, String key) {
  final valueAtKey = value[key];
  if (valueAtKey is! String || valueAtKey.trim().isEmpty) {
    throw const FormatException();
  }
  return valueAtKey.trim();
}

String? _optionalString(Map<String, Object?> value, String key) {
  final valueAtKey = value[key];
  if (valueAtKey == null) return null;
  if (valueAtKey is! String) throw const FormatException();
  final trimmed = valueAtKey.trim();
  return trimmed.isEmpty ? null : trimmed;
}

String _uuid(Map<String, Object?> value, String key) {
  final result = _requiredString(value, key);
  if (!_isUuid(result)) throw const FormatException();
  return result;
}

String? _optionalUuid(Map<String, Object?> value, String key) {
  final valueAtKey = value[key];
  if (valueAtKey == null) return null;
  if (valueAtKey is! String || !_isUuid(valueAtKey))
    throw const FormatException();
  return valueAtKey;
}

DateTime _timestamp(Map<String, Object?> value, String key) {
  final timestamp = DateTime.tryParse(_requiredString(value, key));
  if (timestamp == null) throw const FormatException();
  return timestamp.toUtc();
}

DateTime? _optionalTimestamp(Map<String, Object?> value, String key) {
  final valueAtKey = value[key];
  if (valueAtKey == null) return null;
  if (valueAtKey is! String) return null;
  final timestamp = DateTime.tryParse(valueAtKey);
  return timestamp?.toUtc();
}

ReportGenerationStatus _status(Map<String, Object?> value) {
  final raw = _requiredString(value, 'status').toLowerCase();
  return switch (raw) {
    'queued' => ReportGenerationStatus.queued,
    'running' => ReportGenerationStatus.running,
    'retryable' => ReportGenerationStatus.retryable,
    'succeeded' => ReportGenerationStatus.succeeded,
    'failed' || 'cancelled' => ReportGenerationStatus.failed,
    _ => ReportGenerationStatus.queued,
  };
}

bool _hasValidIdempotencyKey(String? value) =>
    value != null && value.trim().length >= 16 && value.trim().length <= 128;

bool _isUuid(String value) => RegExp(
  r'^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$',
).hasMatch(value);
