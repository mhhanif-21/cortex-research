// Purpose: verify T01 API metadata preservation and safe typed error mapping.

import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/api/fake_core_api_client.dart';

void main() {
  test(
    'mutation preserves auth, correlation, and idempotency metadata',
    () async {
      final client = FakeCoreApiClient();
      final result = await client.send<String>(
        ApiCommand<String>(
          path: '/triage',
          metadata: const ApiRequestMetadata(
            accessToken: 'token-redacted-in-production',
            correlationId: 'corr-001',
            idempotencyKey: 'idem-001',
          ),
          body: const {'action': 'defer'},
        ),
      );

      expect(result.isSuccess, isTrue);
      expect(client.requests.single.headers, {
        'Authorization': 'Bearer token-redacted-in-production',
        'X-Correlation-Id': 'corr-001',
        'X-Idempotency-Key': 'idem-001',
      });
    },
  );

  test('status codes map to safe typed errors', () {
    expect(ApiError.fromStatusCode(401).kind, ApiErrorKind.unauthorized);
    expect(ApiError.fromStatusCode(409).kind, ApiErrorKind.conflict);
    expect(ApiError.fromStatusCode(404).kind, ApiErrorKind.notFound);
    expect(ApiError.fromStatusCode(503).kind, ApiErrorKind.server);
    expect(ApiError.fromStatusCode(422).kind, ApiErrorKind.validation);
    expect(ApiError.fromStatusCode(503).message, isNot(contains('raw')));
  });

  test(
    'fake client can return deterministic typed failure without transport leakage',
    () async {
      final client = FakeCoreApiClient();
      client.respondWith<String>(
        '/report',
        ApiResult.failure(ApiError.fromStatusCode(409)),
      );

      final result = await client.fetch<String>(
        const ApiQuery<String>(
          path: '/report',
          metadata: ApiRequestMetadata(correlationId: 'corr-002'),
        ),
      );

      expect(result.isSuccess, isFalse);
      expect(result.error?.kind, ApiErrorKind.conflict);
      expect(result.error?.message, 'Permintaan bertentangan dengan data yang lebih baru.');
    },
  );
}
