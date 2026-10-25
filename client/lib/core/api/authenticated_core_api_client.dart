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
    int? accountGeneration,
  }) : _delegate = delegate,
       _session = session,
       _accountGeneration = accountGeneration;

  final CoreApiClient _delegate;
  final SupabaseAuthSessionManager _session;
  final int? _accountGeneration;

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
    final generation = _accountGeneration ?? _session.accountGeneration;
    bool isCurrent() => generation == _session.accountGeneration;
    ApiResult<T> denied() => ApiResult<T>.failure(ApiError.fromStatusCode(401));
    if (!isCurrent()) return denied();
    if (!await _session.ensureUsable()) {
      // Gangguan refresh jaringan mempertahankan sesi dan tidak memicu logout.
      return ApiResult<T>.failure(
        _session.session == null
            ? ApiError.fromStatusCode(401)
            : ApiError.offline(),
      );
    }
    if (!isCurrent()) return denied();
    final sentToken = _session.accessToken;
    var result = await operation(_withCurrentToken(metadata));
    if (!isCurrent()) return denied();
    if (result.error?.kind == ApiErrorKind.unauthorized) {
      final refreshed =
          sentToken != _session.accessToken || await _session.refresh();
      if (!isCurrent()) return denied();
      if (!refreshed) {
        return result;
      }
      result = await operation(_withCurrentToken(metadata));
      if (!isCurrent()) return denied();
    }
    final kind = result.error?.kind;
    if (kind == ApiErrorKind.unauthorized || kind == ApiErrorKind.forbidden) {
      await _session.rejectSession(
        accessRevoked: kind == ApiErrorKind.forbidden,
      );
    }
    return result;
  }

  ApiRequestMetadata _withCurrentToken(ApiRequestMetadata metadata) {
    return metadata.copyWith(accessToken: _session.accessToken);
  }
}
