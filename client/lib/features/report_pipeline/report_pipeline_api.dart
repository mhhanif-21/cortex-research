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

  Future<ApiResult<ReportArtifactRead>> getReport({
    required String reportId,
    required ApiRequestMetadata metadata,
  });
}

class CoreReportPipelineApi implements ReportPipelineApi {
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

class FakeReportPipelineApi implements ReportPipelineApi {
  FakeReportPipelineApi({
    this.submitHandler,
    this.statusHandler,
    this.reportHandler,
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
  final Future<ApiResult<ReportArtifactRead>> Function(
    String reportId,
    ApiRequestMetadata metadata,
  )?
  reportHandler;

  final List<String> submittedPaperIds = <String>[];
  final List<String> polledJobIds = <String>[];
  final List<String> readReportIds = <String>[];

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
  Future<ApiResult<ReportArtifactRead>> getReport({
    required String reportId,
    required ApiRequestMetadata metadata,
  }) async {
    readReportIds.add(reportId);
    if (reportHandler != null) return reportHandler!(reportId, metadata);
    return ApiResult<ReportArtifactRead>.failure(ApiError.fromStatusCode(503));
  }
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
  return ReportGenerationState(
    jobId: _uuid(value, 'job_id'),
    paperId: _uuid(value, 'paper_id'),
    pipelineVersion: pipelineVersion,
    status: _status(value),
    reportId: reportId,
    failureCode: failureCode,
    updatedAt: _timestamp(value, 'updated_at'),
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

Map<String, Object?> _objectMap(Object? value) {
  if (value is! Map) throw const FormatException();
  final mapped = <String, Object?>{};
  for (final entry in value.entries) {
    if (entry.key is! String) throw const FormatException();
    mapped[entry.key as String] = entry.value;
  }
  return mapped;
}

String _requiredString(Map<String, Object?> value, String key) {
  final result = value[key];
  if (result is! String || result.trim().isEmpty) throw const FormatException();
  return result;
}

String? _optionalString(Map<String, Object?> value, String key) {
  final result = value[key];
  if (result == null) return null;
  if (result is! String || result.trim().isEmpty) throw const FormatException();
  return result;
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

ReportGenerationStatus _status(Map<String, Object?> value) {
  return switch (_requiredString(value, 'status')) {
    'queued' => ReportGenerationStatus.queued,
    'running' => ReportGenerationStatus.running,
    'succeeded' => ReportGenerationStatus.succeeded,
    'failed' => ReportGenerationStatus.failed,
    _ => throw const FormatException(),
  };
}

bool _hasValidIdempotencyKey(String? value) =>
    value != null && value.trim().length >= 16 && value.trim().length <= 128;

bool _isUuid(String value) => RegExp(
  r'^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$',
).hasMatch(value);
