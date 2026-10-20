// Purpose: verify the real Supabase/Core login gate and production composition.
// Boundary: local transports here are isolated unit/structural test doubles;
// production composition remains bound to secure storage and Core repositories.

import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/api/core_api_client.dart';
import 'package:cortex_research_client/core/api/http_core_api_client.dart';
import 'package:cortex_research_client/core/auth/supabase_auth.dart';
import 'package:cortex_research_client/features/onboarding/core_onboarding_repository.dart';
import 'package:cortex_research_client/features/onboarding/onboarding_controller.dart';

void main() {
  test(
    'existing usable session is ready only after Core profile check',
    () async {
      final auth = SupabaseAuthSessionManager(
        anonKey: 'test-anon-key',
        transport: _QueueTransport(<CoreHttpResponse>[]),
        store: MemoryAuthSessionStore()
          ..session = AuthSession(
            accessToken: 'test-access-token',
            refreshToken: 'test-refresh-token',
            expiresAtUtc: DateTime.now().toUtc().add(const Duration(hours: 1)),
          ),
      );
      final client = _SequenceCoreClient(<ApiResult<Object?>>[
        ApiResult<Object?>.success(<String, Object?>{
          'timezone': 'Asia/Jakarta',
        }),
      ]);
      expect(await auth.restore(), isTrue);
      final repository = CoreOnboardingRepository(
        auth: auth,
        client: client,
        metadataFactory: ({String? idempotencyKey}) =>
            const ApiRequestMetadata(correlationId: 't16-session-ready'),
      );

      final result = await repository.restoreSession();

      expect(result.kind, LoginResultKind.ready);
      expect(client.queries.single.path, '/v1/settings');
    },
  );

  test(
    'missing provisioned profile returns a deterministic safe state',
    () async {
      final auth = SupabaseAuthSessionManager(
        anonKey: 'test-anon-key',
        transport: _QueueTransport(<CoreHttpResponse>[_authResponse()]),
        store: MemoryAuthSessionStore(),
      );
      final client = _SequenceCoreClient(<ApiResult<Object?>>[
        ApiResult<Object?>.failure(ApiError.fromStatusCode(403)),
      ]);
      final repository = CoreOnboardingRepository(
        auth: auth,
        client: client,
        metadataFactory: ({String? idempotencyKey}) =>
            const ApiRequestMetadata(correlationId: 't16-profile-missing'),
      );

      final result = await repository.signIn(
        email: 'test@example.invalid',
        password: 'test-only-value',
      );

      expect(result.kind, LoginResultKind.profileNotProvisioned);
      expect(result.safeMessage, contains('belum diprovisioning'));
    },
  );

  test('expired session opens the signed-out login state', () async {
    final auth = SupabaseAuthSessionManager(
      anonKey: 'test-anon-key',
      transport: _QueueTransport(<CoreHttpResponse>[
        const CoreHttpResponse(statusCode: 401),
      ]),
      store: MemoryAuthSessionStore()
        ..session = AuthSession(
          accessToken: 'expired-access-token',
          refreshToken: 'test-refresh-token',
          expiresAtUtc: DateTime.now().toUtc().subtract(
            const Duration(minutes: 1),
          ),
        ),
    );
    final repository = CoreOnboardingRepository(
      auth: auth,
      client: _SequenceCoreClient(<ApiResult<Object?>>[]),
      metadataFactory: ({String? idempotencyKey}) =>
          const ApiRequestMetadata(correlationId: 't16-session-expired'),
    );

    final result = await repository.restoreSession();

    expect(result.kind, LoginResultKind.sessionExpired);
    expect(auth.isSignedIn, isFalse);
  });

  test(
    'production login composition has no demo or fake auth binding',
    () async {
      final app = await File('lib/app.dart').readAsString();
      final runtime = await File(
        'lib/core/runtime/production_client_runtime.dart',
      ).readAsString();
      final main = await File('lib/main.dart').readAsString();
      final login = await File(
        'lib/features/onboarding/onboarding_controller.dart',
      ).readAsString();
      final screen = await File(
        'lib/features/onboarding/onboarding_screen.dart',
      ).readAsString();
      final source = <String>[app, runtime, main, login, screen].join('\n');

      expect(runtime, contains('createPlatformAuthSessionStore'));
      expect(runtime, contains('CoreOnboardingRepository'));
      expect(main, isNot(contains('enableLocalFallback')));
      expect(main, contains('productionRuntime: runtime'));
      expect(app, contains('widget.productionRuntime?.onboardingRepository'));
      expect(source, isNot(contains('FakeOnboardingRepository')));
      expect(source, isNot(contains('owner@example.com')));
      expect(source, isNot(contains('password123')));
    },
  );

  test(
    'sign up posts to signup and reports a verification requirement',
    () async {
      final transport = _QueueTransport(<CoreHttpResponse>[
        const CoreHttpResponse(
          statusCode: 200,
          body: <String, Object?>{
            'user': <String, Object?>{
              'id': 'user-1',
              'identities': <Object?>[
                <String, Object?>{'id': 'identity-1'},
              ],
            },
          },
        ),
      ]);
      final auth = SupabaseAuthSessionManager(
        anonKey: 'test-anon-key',
        transport: transport,
        store: MemoryAuthSessionStore(),
      );

      final status = await auth.signUp(
        email: 'User@Example.com',
        password: 'secret123',
      );

      expect(status, AuthOperationStatus.verificationRequired);
      expect(transport.requests.single.method, 'POST');
      expect(transport.requests.single.path, '/auth/v1/signup');
      expect(
        (transport.requests.single.body as Map<String, Object?>)['email'],
        'user@example.com',
      );
    },
  );

  test('resend and recover post the real endpoints with safe bodies', () async {
    final transport = _QueueTransport(<CoreHttpResponse>[
      const CoreHttpResponse(statusCode: 200),
      const CoreHttpResponse(statusCode: 200),
    ]);
    final auth = SupabaseAuthSessionManager(
      anonKey: 'test-anon-key',
      transport: transport,
      store: MemoryAuthSessionStore(),
    );

    expect(
      await auth.resendConfirmation(email: 'user@example.com'),
      AuthOperationStatus.success,
    );
    expect(
      await auth.recoverPassword(email: 'user@example.com'),
      AuthOperationStatus.success,
    );

    expect(transport.requests[0].path, '/auth/v1/resend');
    expect(
      (transport.requests[0].body as Map<String, Object?>)['type'],
      'signup',
    );
    expect(transport.requests[1].path, '/auth/v1/recover');
    expect(
      (transport.requests[1].body as Map<String, Object?>)['email'],
      'user@example.com',
    );
  });

  test(
    'password update uses the bearer session and keeps it on failure',
    () async {
      final transport = _QueueTransport(<CoreHttpResponse>[
        const CoreHttpResponse(
          statusCode: 400,
          body: <String, Object?>{'error_code': 'weak_password'},
        ),
      ]);
      final auth = SupabaseAuthSessionManager(
        anonKey: 'test-anon-key',
        transport: transport,
        store: MemoryAuthSessionStore()
          ..session = AuthSession(
            accessToken: 'session-token',
            refreshToken: 'test-refresh-token',
            expiresAtUtc: DateTime.now().toUtc().add(const Duration(hours: 1)),
          ),
      );
      expect(await auth.restore(), isTrue);

      final status = await auth.updatePassword(newPassword: 'short');

      expect(status, AuthOperationStatus.invalidInput);
      expect(transport.requests.single.method, 'PUT');
      expect(transport.requests.single.path, '/auth/v1/user');
      expect(
        transport.requests.single.headers['Authorization'],
        'Bearer session-token',
      );
      expect(auth.isSignedIn, isTrue);
    },
  );
}

CoreHttpResponse _authResponse() {
  return CoreHttpResponse(
    statusCode: 200,
    body: <String, Object?>{
      'access_token': 'test-access-token',
      'refresh_token': 'test-refresh-token',
      'expires_in': 3600,
      'user': <String, Object?>{'id': 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'},
    },
  );
}

class _QueueTransport implements CoreHttpTransport {
  _QueueTransport(this.responses);

  final List<CoreHttpResponse> responses;
  final List<CoreHttpRequest> requests = <CoreHttpRequest>[];

  @override
  Future<CoreHttpResponse> execute(CoreHttpRequest request) async {
    requests.add(request);
    return responses.removeAt(0);
  }
}

class _SequenceCoreClient implements CoreApiClient {
  _SequenceCoreClient(this.results);

  final List<ApiResult<Object?>> results;
  final List<ApiQuery<Object?>> queries = <ApiQuery<Object?>>[];

  @override
  Future<ApiResult<T>> fetch<T>(ApiQuery<T> query) async {
    queries.add(ApiQuery<Object?>(path: query.path, metadata: query.metadata));
    return results.removeAt(0) as ApiResult<T>;
  }

  @override
  Future<ApiResult<T>> send<T>(ApiCommand<T> command) async {
    return results.removeAt(0) as ApiResult<T>;
  }
}
