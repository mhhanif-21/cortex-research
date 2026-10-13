// Purpose: mengikat transport Core bertipe ke sesi Supabase saat ini.
// Dekorator ini hanya menyuntikkan token akses bearer dan mengulang satu permintaan sesi kedaluwarsa setelah penyegaran; kredensial penyedia tidak pernah melintas ke lapisan fitur.

import 'api_models.dart';
import 'core_api_client.dart';
import '../auth/supabase_auth.dart';

class AuthenticatedCoreApiClient
    implements CoreApiClient, MultipartCoreApiClient {
  AuthenticatedCoreApiClient({
    required CoreApiClient delegate,
    required SupabaseAuthSessionManager session,
  }) : _delegate = delegate,
       _session = session;

  final CoreApiClient _delegate;
  final SupabaseAuthSessionManager _session;

  @override
  Future<ApiResult<T>> fetch<T>(ApiQuery<T> query) {
    return _execute<T>(
      query.metadata,
      (metadata) =>
          _delegate.fetch<T>(ApiQuery<T>(path: query.path, metadata: metadata)),
    );
  }

  @override
  Future<ApiResult<T>> send<T>(ApiCommand<T> command) {
    return _execute<T>(
      command.metadata,
      (metadata) => _delegate.send<T>(
        ApiCommand<T>(
          path: command.path,
          metadata: metadata,
          body: command.body,
          method: command.method,
        ),
      ),
    );
  }

  @override
  Future<ApiResult<T>> sendMultipart<T>(ApiMultipartCommand<T> command) {
    if (_delegate is! MultipartCoreApiClient) {
      return Future<ApiResult<T>>.value(
        ApiResult<T>.failure(ApiError.fromStatusCode(503)),
      );
    }
    final multipartDelegate = _delegate as MultipartCoreApiClient;
    return _execute<T>(
      command.metadata,
      (metadata) => multipartDelegate.sendMultipart<T>(
        ApiMultipartCommand<T>(
          path: command.path,
          metadata: metadata,
          fields: command.fields,
          file: command.file,
          method: command.method,
        ),
      ),
    );
  }

  Future<ApiResult<T>> _execute<T>(
    ApiRequestMetadata metadata,
    Future<ApiResult<T>> Function(ApiRequestMetadata metadata) operation,
  ) async {
    if (!await _session.ensureUsable()) {
      return ApiResult<T>.failure(ApiError.fromStatusCode(401));
    }

    final first = await operation(_withCurrentToken(metadata));
    if (first.error?.kind != ApiErrorKind.unauthorized) return first;

    // A single refresh-and-retry is safe for commands because mutations carry
    // their stable idempotency key. A second 401 is returned unchanged.
    if (!await _session.refresh()) return first;
    return operation(_withCurrentToken(metadata));
  }

  ApiRequestMetadata _withCurrentToken(ApiRequestMetadata metadata) {
    return metadata.copyWith(accessToken: _session.accessToken);
  }
}
