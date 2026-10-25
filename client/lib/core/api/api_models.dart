// Purpose: mendefinisikan model permintaan, hasil, dan galat aman yang netral transport.
// Lapisan ini hanya membawa metadata dan hasil bertipe, tanpa mengekspos pengecualian transport atau muatan penyedia ke lapisan presentasi.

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
    this.idempotencyHeaderName = 'X-Idempotency-Key',
  });

  final String? accessToken;
  final String correlationId;
  final String? idempotencyKey;
  final String idempotencyHeaderName;

  ApiRequestMetadata copyWith({
    String? accessToken,
    String? correlationId,
    String? idempotencyKey,
    String? idempotencyHeaderName,
  }) {
    return ApiRequestMetadata(
      accessToken: accessToken ?? this.accessToken,
      correlationId: correlationId ?? this.correlationId,
      idempotencyKey: idempotencyKey ?? this.idempotencyKey,
      idempotencyHeaderName:
          idempotencyHeaderName ?? this.idempotencyHeaderName,
    );
  }

  Map<String, String> toHeaders() {
    final headers = <String, String>{'X-Correlation-Id': correlationId};
    if (accessToken != null && accessToken!.isNotEmpty) {
      headers['Authorization'] = 'Bearer $accessToken';
    }
    if (idempotencyKey != null && idempotencyKey!.isNotEmpty) {
      // Report v2 uses X-Idempotency-Key. The legacy paper triage endpoint
      // still accepts Idempotency-Key, so the adapter selects the name at the
      // boundary instead of duplicating transport logic in feature code.
      headers[idempotencyHeaderName] = idempotencyKey!;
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
    this.method = 'POST',
  });

  final String path;
  final ApiRequestMetadata metadata;
  final Object? body;
  final String method;
}

/// A selected private file sent as one bounded multipart part.
///
/// The bytes remain in memory only for the upload request. Callers must never
/// persist the source path or artifact payload in application state.
class ApiMultipartFile {
  const ApiMultipartFile({
    required this.fieldName,
    required this.fileName,
    required this.contentType,
    required this.bytes,
  });

  final String fieldName;
  final String fileName;
  final String contentType;
  final List<int> bytes;
}

/// Typed multipart mutation for the private ONNX upload boundary.
class ApiMultipartCommand<T> {
  const ApiMultipartCommand({
    required this.path,
    required this.metadata,
    required this.fields,
    required this.file,
    this.method = 'POST',
  });

  final String path;
  final ApiRequestMetadata metadata;
  final Map<String, String> fields;
  final ApiMultipartFile file;
  final String method;
}

enum ApiErrorKind {
  offline,
  unauthorized,
  forbidden,
  notFound,
  validation,
  conflict,
  server,
  unexpected,
}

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

  /// Membedakan kegagalan jaringan dari respons galat server yang nyata.
  factory ApiError.offline() => const ApiError(
    kind: ApiErrorKind.offline,
    statusCode: 0,
    message: 'Network is unavailable. Please try again.',
  );

  factory ApiError.fromStatusCode(int statusCode, {String? serverMessage}) {
    if (statusCode == 401) {
      return const ApiError(
        kind: ApiErrorKind.unauthorized,
        statusCode: 401,
        message: 'Sesi Anda telah berakhir. Silakan masuk kembali.',
      );
    }
    if (statusCode == 403) {
      return const ApiError(
        kind: ApiErrorKind.forbidden,
        statusCode: 403,
        message: 'Anda tidak memiliki akses ke sumber daya ini.',
      );
    }
    if (statusCode == 404) {
      return const ApiError(
        kind: ApiErrorKind.notFound,
        statusCode: 404,
        message: 'Sumber daya yang diminta tidak tersedia.',
      );
    }
    if (statusCode == 409) {
      return const ApiError(
        kind: ApiErrorKind.conflict,
        statusCode: 409,
        message: 'Permintaan bertentangan dengan data yang lebih baru.',
      );
    }
    if (statusCode >= 500) {
      return const ApiError(
        kind: ApiErrorKind.server,
        statusCode: 500,
        message: 'Layanan sementara tidak tersedia. Silakan coba lagi.',
      );
    }
    if (statusCode == 422 || statusCode == 400) {
      final effectiveMessage =
          (serverMessage != null && serverMessage.trim().isNotEmpty)
          ? serverMessage.trim()
          : null;
      return ApiError(
        kind: ApiErrorKind.validation,
        statusCode: 422,
        message: effectiveMessage ?? 'Permintaan tidak dapat divalidasi.',
      );
    }
    return const ApiError(
      kind: ApiErrorKind.unexpected,
      statusCode: 0,
      message: 'Permintaan tidak dapat diselesaikan.',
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
