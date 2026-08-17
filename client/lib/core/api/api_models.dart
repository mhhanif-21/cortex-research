// Purpose: define the transport-neutral request, result, and safe error models.
// Boundary: this layer carries metadata and typed outcomes; it never exposes raw
// transport exceptions or provider payloads to presentation code.

/// Metadata attached to every Core API request.
///
/// [accessToken] is converted to an Authorization header, while
/// [correlationId] and [idempotencyKey] preserve request tracing and mutation
/// deduplication across the client/API boundary.
class ApiRequestMetadata {
  const ApiRequestMetadata({
    required this.correlationId,
    this.accessToken,
    this.idempotencyKey,
  });

  final String? accessToken;
  final String correlationId;
  final String? idempotencyKey;

  Map<String, String> toHeaders() {
    final headers = <String, String>{'X-Correlation-Id': correlationId};
    if (accessToken != null && accessToken!.isNotEmpty) {
      headers['Authorization'] = 'Bearer $accessToken';
    }
    if (idempotencyKey != null && idempotencyKey!.isNotEmpty) {
      headers['Idempotency-Key'] = idempotencyKey!;
    }
    return headers;
  }
}

/// A typed query sent through [CoreApiClient].
class ApiQuery<T> {
  const ApiQuery({required this.path, required this.metadata});

  final String path;
  final ApiRequestMetadata metadata;
}

/// A typed mutation sent through [CoreApiClient].
class ApiCommand<T> {
  const ApiCommand({
    required this.path,
    required this.metadata,
    this.body,
  });

  final String path;
  final ApiRequestMetadata metadata;
  final Object? body;
}

enum ApiErrorKind { unauthorized, conflict, server, unexpected }

/// Safe, typed API error. Raw response bodies are intentionally excluded.
class ApiError {
  const ApiError({
    required this.kind,
    required this.statusCode,
    required this.message,
  });

  final ApiErrorKind kind;
  final int statusCode;
  final String message;

  factory ApiError.fromStatusCode(int statusCode) {
    if (statusCode == 401) {
      return const ApiError(
        kind: ApiErrorKind.unauthorized,
        statusCode: 401,
        message: 'Session is no longer valid.',
      );
    }
    if (statusCode == 409) {
      return const ApiError(
        kind: ApiErrorKind.conflict,
        statusCode: 409,
        message: 'The request conflicts with newer data.',
      );
    }
    if (statusCode >= 500) {
      return const ApiError(
        kind: ApiErrorKind.server,
        statusCode: 500,
        message: 'The service is temporarily unavailable.',
      );
    }
    return const ApiError(
      kind: ApiErrorKind.unexpected,
      statusCode: 0,
      message: 'The request could not be completed.',
    );
  }
}

/// Result wrapper used by the adapter so UI code handles success and failure
/// explicitly instead of catching transport-specific exceptions.
class ApiResult<T> {
  const ApiResult._({this.value, this.error});

  final T? value;
  final ApiError? error;

  bool get isSuccess => error == null;

  factory ApiResult.success(T? value) => ApiResult._(value: value);

  factory ApiResult.failure(ApiError error) => ApiResult._(error: error);
}
