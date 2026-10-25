// Memverifikasi pemutusan scope akun, mutualisasi refresh, dan respons terlambat.

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/app.dart';
import 'package:cortex_research_client/core/navigation/app_routes.dart';
import 'package:cortex_research_client/features/reader/reader_offline_store.dart';
import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/api/authenticated_core_api_client.dart';
import 'package:cortex_research_client/core/api/core_api_client.dart';
import 'package:cortex_research_client/core/api/core_http_transport.dart';
import 'package:cortex_research_client/core/runtime/client_runtime_config.dart';
import 'package:cortex_research_client/core/runtime/production_client_runtime.dart';
import 'package:cortex_research_client/core/auth/supabase_auth.dart';

import 'support/fake_core_api_client.dart';
import 'support/session_cache_test_support.dart';

const _query = ApiQuery<Object?>(
  path: '/v1/settings',
  metadata: ApiRequestMetadata(correlationId: 'session-test'),
);
const _config = ClientRuntimeConfig(
  coreApiBaseUrl: 'https://core.example/',
  supabaseUrl: 'https://auth.example/',
  supabaseAnonKey: 'test-public-key',
  androidApplicationId: 'com.cortexresearch.client',
);

/// Menahan hasil Core agar akun dapat diganti sebelum respons diterima.
class _DelayedCoreClient implements CoreApiClient {
  final response = Completer<ApiResult<Object?>>();
  final started = Completer<void>();
  int calls = 0;

  /// Mencatat awal permintaan lalu menunggu respons skenario.
  @override
  Future<ApiResult<T>> fetch<T>(ApiQuery<T> query) async {
    calls++;
    if (!started.isCompleted) started.complete();
    return await response.future as ApiResult<T>;
  }

  /// Menyediakan perilaku penundaan sama untuk mutasi.
  @override
  Future<ApiResult<T>> send<T>(ApiCommand<T> command) =>
      fetch<T>(ApiQuery<T>(path: command.path, metadata: command.metadata));
}

/// Membuat client terikat pada generasi akun saat ini.
AuthenticatedCoreApiClient _bound(
  CoreApiClient delegate,
  SupabaseAuthSessionManager auth,
) => AuthenticatedCoreApiClient(
  delegate: delegate,
  session: auth,
  accountGeneration: auth.accountGeneration,
);

/// Mencatat mutasi navigasi untuk mendeteksi callback dari scope yang berakhir.
class _NavigationObserver extends NavigatorObserver {
  int pushes = 0;

  /// Menghitung rute yang benar-benar dipasang oleh shell.
  @override
  void didPush(Route<dynamic> route, Route<dynamic>? previousRoute) {
    pushes++;
    super.didPush(route, previousRoute);
  }
}

void main() {
  testWidgets(
    'queued logout navigation cannot replace a newly signed-in account route',
    (tester) async {
      final auth = await restoredTestSession(
        SessionTestTransport((_) async => sessionResponse('account-b')),
      );
      final runtime = ProductionClientRuntime(
        config: _config,
        auth: auth,
        client: FakeCoreApiClient(),
        cacheStore: isolatedReaderCache(),
      );
      addTearDown(runtime.dispose);
      final observer = _NavigationObserver();
      await tester.pumpWidget(
        CortexResearchApp(
          productionRuntime: runtime,
          navigatorObservers: [observer],
          session: const SessionState(isActive: false, isSetupComplete: false),
          initialPath: AppRoutes.login,
        ),
      );
      await tester.pumpAndSettle();
      final before = observer.pushes;
      await auth.rejectSession(accessRevoked: true);
      await auth.signIn(email: 'b@example.invalid', password: 'test-password');
      await tester.pumpAndSettle();
      expect(observer.pushes, before);
      expect(auth.userId, 'account-b');
      expect(find.byKey(const ValueKey('system-access-revoked')), findsNothing);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'release login hides public registration and revoked session clears navigation',
    (tester) async {
      final auth = await restoredTestSession(
        SessionTestTransport(
          (_) async => const CoreHttpResponse(statusCode: 204),
        ),
      );
      final runtime = ProductionClientRuntime(
        config: _config,
        auth: auth,
        client: FakeCoreApiClient(),
        cacheStore: isolatedReaderCache(),
      );
      addTearDown(runtime.dispose);
      await tester.pumpWidget(
        CortexResearchApp(
          productionRuntime: runtime,
          session: const SessionState(isActive: false, isSetupComplete: false),
          initialPath: AppRoutes.login,
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Create account'), findsNothing);
      expect(find.text('Forgot password?'), findsOneWidget);
      await auth.rejectSession(accessRevoked: true);
      await tester.pumpAndSettle();
      expect(
        find.byKey(const ValueKey('system-access-revoked')),
        findsOneWidget,
      );
      await tester.tap(find.text('Sign out'));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('sign-in')), findsOneWidget);
      expect(find.byKey(const ValueKey('system-access-revoked')), findsNothing);
      await tester.pumpWidget(const SizedBox());
    },
  );

  test('logout clears the prior account encrypted reports and keys', () async {
    final auth = await restoredTestSession(
      SessionTestTransport(
        (_) async => const CoreHttpResponse(statusCode: 204),
      ),
    );
    final keys = MemoryReaderCacheKeys();
    final store = isolatedReaderCache(keys: keys);
    final runtime = ProductionClientRuntime(
      config: _config,
      auth: auth,
      client: FakeCoreApiClient(),
      cacheStore: store,
    );
    addTearDown(runtime.dispose);
    await store.write(
      accountId: 'account-a',
      reportId: 'report',
      report: CachedReaderReport.fromArtifact(
        artifact: cacheTestArtifact('report'),
        savedAt: DateTime.now().toUtc(),
      ),
    );
    expect(keys.keys, contains('account-a'));
    await auth.signOut();
    expect(
      await store.read(accountId: 'account-a', reportId: 'report'),
      isNull,
    );
    expect(keys.keys, isEmpty);
  });

  test(
    'signed-out runtime rebuilds reader and feature repositories after first login',
    () async {
      final transport = SessionTestTransport(
        (_) async => sessionResponse('account-a'),
      );
      final auth = SupabaseAuthSessionManager(
        anonKey: 'public',
        transport: transport,
        store: MemoryAuthSessionStore(),
      );
      final runtime = ProductionClientRuntime(
        config: _config,
        auth: auth,
        client: FakeCoreApiClient(),
        cacheStore: isolatedReaderCache(),
      );
      addTearDown(runtime.dispose);
      final before = runtime.readerRepository;
      expect(before.accountId, isNull);
      await auth.signIn(
        email: 'owner@example.invalid',
        password: 'test-password',
      );
      expect(runtime.readerRepository, isNot(same(before)));
      expect(runtime.readerRepository.accountId, 'account-a');
    },
  );

  test(
    'same-account refresh retains repositories and account generation',
    () async {
      final transport = SessionTestTransport(
        (_) async => sessionResponse('account-a', token: 'new'),
      );
      final auth = await restoredTestSession(transport);
      final runtime = ProductionClientRuntime(
        config: _config,
        auth: auth,
        client: FakeCoreApiClient(),
        cacheStore: isolatedReaderCache(),
      );
      addTearDown(runtime.dispose);
      final reader = runtime.readerRepository;
      final library = runtime.libraryRepository;
      final generation = auth.accountGeneration;
      expect(await auth.refresh(), isTrue);
      expect(auth.accountGeneration, generation);
      expect(runtime.readerRepository, same(reader));
      expect(runtime.libraryRepository, same(library));
    },
  );

  test(
    'logout A and login B discards all stateful repositories and rejects old client',
    () async {
      final transport = SessionTestTransport(
        (request) async => request.path.endsWith('/logout')
            ? const CoreHttpResponse(statusCode: 204)
            : sessionResponse('account-b'),
      );
      final auth = await restoredTestSession(transport);
      final delegate = FakeCoreApiClient();
      final runtime = ProductionClientRuntime(
        config: _config,
        auth: auth,
        client: delegate,
        cacheStore: isolatedReaderCache(),
      );
      addTearDown(runtime.dispose);
      final old = [
        runtime.readerRepository,
        runtime.libraryRepository,
        runtime.exploreRepository,
        runtime.notificationRepository,
        runtime.readerPreferencesRepository,
      ];
      final client = _bound(delegate, auth);
      await auth.signOut();
      await auth.signIn(email: 'b@example.invalid', password: 'test-password');
      final current = [
        runtime.readerRepository,
        runtime.libraryRepository,
        runtime.exploreRepository,
        runtime.notificationRepository,
        runtime.readerPreferencesRepository,
      ];
      for (var i = 0; i < old.length; i++) {
        expect(current[i], isNot(same(old[i])));
      }
      expect(runtime.readerRepository.accountId, 'account-b');
      expect(
        (await client.fetch(_query)).error?.kind,
        ApiErrorKind.unauthorized,
      );
      expect(delegate.requests, isEmpty);
    },
  );

  test('response from account A cannot cross logout and login B', () async {
    final transport = SessionTestTransport(
      (_) async => sessionResponse('account-b'),
    );
    final auth = await restoredTestSession(transport);
    final delegate = _DelayedCoreClient();
    final pending = _bound(delegate, auth).fetch(_query);
    await delegate.started.future;
    await auth.signOut();
    await auth.signIn(email: 'b@example.invalid', password: 'password');
    delegate.response.complete(ApiResult<Object?>.success({'account': 'a'}));
    final result = await pending;
    expect(result.isSuccess, isFalse);
    expect(result.value, isNull);
    expect(auth.userId, 'account-b');
  });

  test(
    'concurrent refresh shares one provider call and logout rejects its late result',
    () async {
      final response = Completer<CoreHttpResponse>();
      final transport = SessionTestTransport((_) => response.future);
      final auth = await restoredTestSession(transport);
      final first = auth.refresh();
      final second = auth.refresh();
      expect(transport.requests, hasLength(1));
      await auth.rejectSession();
      response.complete(sessionResponse('account-a', token: 'late'));
      expect(await first, isFalse);
      expect(await second, isFalse);
      expect(auth.session, isNull);
    },
  );

  for (final status in [401, 403]) {
    test('HTTP $status ends denied session without refresh loop', () async {
      final transport = SessionTestTransport(
        (_) async => sessionResponse('account-a', token: 'new'),
      );
      final auth = await restoredTestSession(transport);
      final delegate = FakeCoreApiClient()
        ..respondWith<Object?>(
          _query.path,
          ApiResult<Object?>.failure(ApiError.fromStatusCode(status)),
        );
      final result = await _bound(delegate, auth).fetch(_query);
      expect(result.error?.statusCode, status);
      expect(auth.session, isNull);
      expect(auth.accessRevoked, status == 403);
      expect(delegate.requests.length, status == 401 ? 2 : 1);
      expect(transport.requests.length, status == 401 ? 1 : 0);
    });
  }

  test(
    'network failure after rejected token keeps session but never becomes offline fallback',
    () async {
      final transport = SessionTestTransport(
        (_) async => throw const CoreTransportException(),
      );
      final auth = await restoredTestSession(transport);
      final delegate = FakeCoreApiClient()
        ..respondWith<Object?>(
          _query.path,
          ApiResult<Object?>.failure(ApiError.fromStatusCode(401)),
        );
      expect(
        (await _bound(delegate, auth).fetch(_query)).error?.statusCode,
        401,
      );
      expect(auth.session, isNotNull);
    },
  );

  test('ordinary offline failure keeps the authenticated session', () async {
    final auth = await restoredTestSession(
      SessionTestTransport((_) async => throw const CoreTransportException()),
    );
    final delegate = FakeCoreApiClient()
      ..respondWith<Object?>(
        _query.path,
        ApiResult<Object?>.failure(ApiError.offline()),
      );
    expect(
      (await _bound(delegate, auth).fetch(_query)).error?.kind,
      ApiErrorKind.offline,
    );
    expect(auth.isSignedIn, isTrue);
  });
}
