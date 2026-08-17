// Purpose: expose the Core API boundary consumed by all mobile screens.
// Boundary: implementations may use REST or deterministic fixtures, but the
// presentation layer only sees typed requests and [ApiResult] outcomes.

import 'api_models.dart';

abstract interface class CoreApiClient {
  /// Sends a mutation with auth, tracing, and optional idempotency metadata.
  Future<ApiResult<T>> send<T>(ApiCommand<T> command);

  /// Fetches a resource without allowing transport details to leak upward.
  Future<ApiResult<T>> fetch<T>(ApiQuery<T> query);
}
