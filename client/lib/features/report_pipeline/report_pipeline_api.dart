// Purpose: mengadaptasi endpoint Core Batch 6 yang stabil ke DTO klien aman berversi.
// Hanya field v2 yang diizinkan yang didekode; muatan cacat atau tak terduga menjadi galat aman generik alih-alih data UI.

import '../../core/api/api_models.dart';
import '../../core/api/core_api_client.dart';
import '../../core/api/json_codec.dart';
import '../../core/api/request_ids.dart';
import 'report_pipeline_models.dart';
import '../report_formats/report_format_reference.dart';

typedef ReportRequestMetadataFactory =
    ApiRequestMetadata Function({String? idempotencyKey});

abstract interface class ReportPipelineApi {
  Future<ApiResult<ReportGenerationSubmission>> submit({
    required String paperId,
    required ApiRequestMetadata metadata,
    String? pipelineVersion,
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
  /// Membaca kategori dan format yang tersedia di seluruh pustaka akun.
  Future<ApiResult<ReportFacets>> listFacets({
    required ApiRequestMetadata metadata,
  });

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

abstract interface class ReportFormatsApi {
  Future<ApiResult<ReportFormats>> listFormatsForPaper({
    required String paperId,
    required ApiRequestMetadata metadata,
  });
}

class ReportLibraryQuery {
  const ReportLibraryQuery({
    this.keyword,
    this.category,
    this.pipelineVersion,
    this.sort = 'newest',
    this.groupByPaper = false,
    this.formatId,
  });

  final String? keyword;
  final String? category;
  final String? pipelineVersion;
  final String sort;
  final bool groupByPaper;
  final String? formatId;
}

class CoreReportPipelineApi
    implements ReportPipelineApi, ReportLibraryApi, ReportFormatsApi {
  CoreReportPipelineApi({required CoreApiClient client}) : _client = client;

  final CoreApiClient _client;

  /// Mengambil pilihan filter lengkap untuk pustaka pengguna.
  @override
  Future<ApiResult<ReportFacets>> listFacets({
    required ApiRequestMetadata metadata,
  }) async {
    final result = await _client.fetch<Object?>(
      ApiQuery<Object?>(path: '/v1/reports/facets', metadata: metadata),
    );
    return _decode(result, _reportFacetsFromJson);
  }

  @override
  Future<ApiResult<ReportGenerationSubmission>> submit({
    required String paperId,
    required ApiRequestMetadata metadata,
    String? pipelineVersion,
  }) async {
    if (!isUuidValue(paperId) ||
        (pipelineVersion != null &&
            !supportedPipelineVersions.contains(pipelineVersion)) ||
        !_hasValidIdempotencyKey(metadata.idempotencyKey)) {
      return ApiResult<ReportGenerationSubmission>.failure(
        ApiError.fromStatusCode(422),
      );
    }
    final body = <String, Object?>{'paper_id': paperId};
    // Format null diserahkan ke Core agar memakai format default pengaturan.
    if (pipelineVersion != null) body['pipeline_version'] = pipelineVersion;
    final result = await _client.send<Object?>(
      ApiCommand<Object?>(
        path: '/v1/reports/generate',
        metadata: metadata,
        body: body,
      ),
    );
    return _decode(result, _submissionFromJson);
  }

  /// Mengajukan referensi katalog lengkap pada endpoint laporan bersama.
  Future<ApiResult<ReportGenerationSubmission>> submitReference({
    required String paperId,
    required ResolvedFormatReference reference,
    required ApiRequestMetadata metadata,
  }) async {
    if (!isUuidValue(paperId) ||
        !_hasValidIdempotencyKey(metadata.idempotencyKey)) {
      return _validationFailure();
    }
    final result = await _client.send<Object?>(
      ApiCommand(
        path: '/v1/reports/generate',
        metadata: metadata,
        body: {'paper_id': paperId, ...reference.toSubmissionFields()},
      ),
    );
    return _decode(result, _submissionFromJson);
  }

  @override
  Future<ApiResult<ReportGenerationState>> getStatus({
    required String jobId,
    required ApiRequestMetadata metadata,
  }) async {
    if (!isUuidValue(jobId)) return _validationFailure<ReportGenerationState>();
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
    if (!isUuidValue(jobId)) return _validationFailure<ReportGenerationState>();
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
    if (!isUuidValue(reportId)) return _validationFailure<ReportArtifactRead>();
    final result = await _client.fetch<Object?>(
      ApiQuery<Object?>(path: '/v1/reports/$reportId', metadata: metadata),
    );
    return _decode(result, _reportFromJson);
  }

  @override
  Future<ApiResult<ReportFormats>> listFormatsForPaper({
    required String paperId,
    required ApiRequestMetadata metadata,
  }) async {
    if (!isUuidValue(paperId)) return _validationFailure<ReportFormats>();
    final result = await _client.fetch<Object?>(
      ApiQuery<Object?>(
        path: '/v1/papers/$paperId/report-formats',
        metadata: metadata,
      ),
    );
    return _decode(result, _reportFormatsFromJson);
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
    if (query.pipelineVersion != null &&
        !readablePipelineVersions.contains(query.pipelineVersion)) {
      return _validationFailure<ReportLibraryPage>();
    }
    if (query.formatId != null && !isUuidValue(query.formatId!)) {
      return _validationFailure();
    }
    final queryParameters = <String, String>{'page_size': '$pageSize'};
    if (cursor != null && cursor.trim().isNotEmpty) {
      queryParameters['cursor'] = cursor.trim();
    }
    _putText(queryParameters, 'keyword', query.keyword);
    _putText(queryParameters, 'category', query.category);
    _putText(queryParameters, 'pipeline_version', query.pipelineVersion);
    _putText(queryParameters, 'format_id', query.formatId);
    queryParameters['sort'] = query.sort;
    if (query.groupByPaper) queryParameters['group_by_paper'] = 'true';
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
    if (!isUuidValue(reportId) || rating < 1 || rating > 10) {
      return _validationFailure<int>();
    }
    final result = await _client.send<Object?>(
      ApiCommand<Object?>(
        method: 'PUT',
        path: '/v1/reports/$reportId/rating',
        metadata: metadata,
        body: <String, Object?>{'score': rating},
      ),
    );
    if (!result.isSuccess) return ApiResult<int>.failure(result.error!);
    try {
      final value = requireJsonObject(result.value);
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
    if (!isUuidValue(reportId)) return _validationFailure<void>();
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
      return ApiResult<T>.success(decoder(requireJsonObject(result.value)));
    } on FormatException {
      return ApiResult<T>.failure(ApiError.fromStatusCode(500));
    }
  }
}

ApiResult<T> _validationFailure<T>() =>
    ApiResult<T>.failure(ApiError.fromStatusCode(422));

ReportGenerationSubmission _submissionFromJson(Map<String, Object?> value) {
  final pipelineVersion = requireJsonString(value, 'pipeline_version');
  if (!readablePipelineVersions.contains(pipelineVersion)) {
    throw const FormatException();
  }
  return ReportGenerationSubmission(
    jobId: requireJsonUuid(value, 'job_id'),
    paperId: requireJsonUuid(value, 'paper_id'),
    pipelineVersion: pipelineVersion,
    formatId: requireJsonUuidOrNull(value, 'format_id'),
    formatRevision: requireJsonIntOrNull(value, 'format_revision'),
    status: _status(value),
  );
}

ReportGenerationState _statusFromJson(Map<String, Object?> value) {
  final pipelineVersion = requireJsonString(value, 'pipeline_version');
  if (!readablePipelineVersions.contains(pipelineVersion)) {
    throw const FormatException();
  }
  final reportId = requireJsonUuidOrNull(value, 'report_id');
  final failureCode = requireJsonNullableString(value, 'failure_code');
  final nextAttemptAt = readJsonDateTimeUtc(value, 'next_attempt_at');
  final attemptsToday = value['attempts_today'] is int
      ? value['attempts_today'] as int
      : null;
  final maxAttemptsPerDay = value['max_attempts_per_day'] is int
      ? value['max_attempts_per_day'] as int
      : null;
  final canRetryNow = value['can_retry_now'] is bool
      ? value['can_retry_now'] as bool
      : null;
  final errorReason = requireJsonNullableString(value, 'error_reason');
  final paperTitle = requireJsonNullableString(value, 'paper_title');
  final rawAuthors = value['paper_authors'];
  final paperAuthors = rawAuthors is List
      ? rawAuthors.map((e) => e.toString()).toList(growable: false)
      : const <String>[];

  return ReportGenerationState(
    jobId: requireJsonUuid(value, 'job_id'),
    paperId: requireJsonUuid(value, 'paper_id'),
    pipelineVersion: pipelineVersion,
    formatId: requireJsonUuidOrNull(value, 'format_id'),
    formatRevision: requireJsonIntOrNull(value, 'format_revision'),
    status: _status(value),
    reportId: reportId,
    failureCode: failureCode,
    nextAttemptAt: nextAttemptAt,
    attemptsToday: attemptsToday,
    maxAttemptsPerDay: maxAttemptsPerDay,
    canRetryNow: canRetryNow,
    errorReason: errorReason,
    updatedAt: requireJsonDateTimeUtc(value, 'updated_at'),
    paperTitle: paperTitle,
    paperAuthors: paperAuthors,
  );
}

ReportArtifactRead _reportFromJson(Map<String, Object?> value) {
  final pipelineVersion = requireJsonString(value, 'pipeline_version');
  if (!readablePipelineVersions.contains(pipelineVersion)) {
    throw const FormatException();
  }
  final hash = requireJsonNullableString(value, 'rendered_html_hash');
  if (hash != null && !RegExp(r'^sha256:[0-9a-f]{64}$').hasMatch(hash)) {
    throw const FormatException();
  }
  return ReportArtifactRead(
    document: value['document'] == null
        ? null
        : requireJsonObject(value['document']),
    reportId: requireJsonUuid(value, 'report_id'),
    paperId: requireJsonUuid(value, 'paper_id'),
    pipelineVersion: pipelineVersion,
    formatId: requireJsonUuidOrNull(value, 'format_id'),
    formatRevision: requireJsonIntOrNull(value, 'format_revision'),
    formatLabel:
        requireJsonNullableString(value, 'format_label') ??
        reportFormatLabels[pipelineVersion],
    markdownContent: requireJsonString(value, 'markdown_content'),
    htmlContent: requireJsonNullableString(value, 'html_content'),
    renderedHtmlHash: hash,
    signal: value['signal'] is Map
        ? requireJsonObject(value['signal'])
        : const <String, Object?>{},
    rating:
        value['rating'] is int &&
            (value['rating'] as int) >= 1 &&
            (value['rating'] as int) <= 10
        ? value['rating'] as int
        : null,
    generatedAt: requireJsonDateTimeUtc(value, 'generated_at'),
  );
}

ReportFormats _reportFormatsFromJson(Map<String, Object?> value) {
  final rawItems = value['items'];
  if (rawItems is! List) throw const FormatException();
  final items = rawItems
      .map((raw) {
        final item = requireJsonObject(raw);
        final pipelineVersion = requireJsonString(item, 'pipeline_version');
        if (!readablePipelineVersions.contains(pipelineVersion)) {
          throw const FormatException();
        }
        return ReportFormatItem(
          reportId: requireJsonUuid(item, 'report_id'),
          pipelineVersion: pipelineVersion,
          formatId: requireJsonUuidOrNull(item, 'format_id'),
          formatRevision: requireJsonIntOrNull(item, 'format_revision'),
          formatLabel: requireJsonString(item, 'format_label'),
          generatedAt: requireJsonDateTimeUtc(item, 'generated_at'),
        );
      })
      .toList(growable: false);
  return ReportFormats(items: items);
}

ReportFacets _reportFacetsFromJson(Map<String, Object?> value) {
  final rawCategories = value['categories'];
  final rawFormats = value['formats'];
  if (rawCategories is! List || rawFormats is! List) {
    throw const FormatException();
  }
  final categories = rawCategories
      .map((item) {
        if (item is! String || item.trim().isEmpty) {
          throw const FormatException();
        }
        return item;
      })
      .toList(growable: false);
  final formats = rawFormats
      .map((raw) {
        final item = requireJsonObject(raw);
        final version = requireJsonString(item, 'pipeline_version');
        if (!readablePipelineVersions.contains(version)) {
          throw const FormatException();
        }
        return ReportFacetFormat(
          pipelineVersion: version,
          formatId: requireJsonUuidOrNull(item, 'format_id'),
          formatLabel: requireJsonString(item, 'format_label'),
        );
      })
      .toList(growable: false);
  return ReportFacets(categories: categories, formats: formats);
}

ReportLibraryPage _libraryPageFromJson(Map<String, Object?> value) {
  final rawItems = value['items'];
  if (rawItems is! List) throw const FormatException();
  final items = rawItems
      .map((item) => _libraryItemFromJson(requireJsonObject(item)))
      .toList(growable: false);
  return ReportLibraryPage(
    items: items,
    nextCursor: requireJsonNullableString(value, 'next_cursor'),
  );
}

ReportLibraryItem _libraryItemFromJson(Map<String, Object?> value) {
  final signalRefs = value['signal_refs'];
  return ReportLibraryItem(
    reportId: requireJsonUuid(value, 'id'),
    paperId: requireJsonUuid(value, 'paper_id'),
    status: requireJsonString(value, 'status'),
    summary: requireJsonString(value, 'summary'),
    pipelineVersion: requireJsonNullableString(value, 'pipeline_version'),
    signalRefs: signalRefs is List
        ? signalRefs.map((item) => '$item').toList(growable: false)
        : const <String>[],
    generatedAt: requireJsonDateTimeUtc(value, 'generated_at'),
    version: value['version'] is int ? value['version'] as int : 1,
    title: requireJsonNullableString(value, 'title'),
    authors: jsonStringList(value['authors']),
    categories: jsonStringList(value['categories']),
    relevanceTags: jsonStringList(value['relevance_tags']),
    contributionTypes: jsonStringList(value['contribution_types']),
    rating: value['rating'] is int ? value['rating'] as int : null,
  );
}

void _putText(Map<String, String> values, String key, String? value) {
  final normalized = value?.trim();
  if (normalized != null && normalized.isNotEmpty) values[key] = normalized;
}

ReportGenerationStatus _status(Map<String, Object?> value) {
  final raw = requireJsonString(value, 'status').toLowerCase();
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
