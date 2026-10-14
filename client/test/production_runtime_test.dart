// Purpose: regression coverage for the T03 production composition seams.
// Scope: auth persistence/refresh, bearer retry, Core DTO mapping, and guards.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/api/authenticated_core_api_client.dart';
import 'package:cortex_research_client/core/api/core_api_client.dart';
import 'support/fake_core_api_client.dart';
import 'package:cortex_research_client/core/api/http_core_api_client.dart';
import 'package:cortex_research_client/core/auth/supabase_auth.dart';
import 'package:cortex_research_client/core/navigation/app_routes.dart';
import 'package:cortex_research_client/core/runtime/client_runtime_config.dart';
import 'package:cortex_research_client/app.dart';
import 'package:cortex_research_client/features/library/core_library_repository.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_api.dart';
import 'package:cortex_research_client/features/today/core_today_repository.dart';
import 'package:cortex_research_client/features/today/today_models.dart';
import 'package:cortex_research_client/features/triage/core_triage_outbox.dart';
import 'package:cortex_research_client/features/triage/triage_models.dart';

void main() {
  test(
    'Supabase auth stores a session and refreshes without a new refresh token',
    () async {
      final store = MemoryAuthSessionStore();
      final transport = _QueueTransport(<CoreHttpResponse>[
        _authResponse(
          accessToken: 'access-1',
          refreshToken: 'refresh-1',
          userId: 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
        ),
        _authResponse(
          accessToken: 'access-2',
          refreshToken: null,
          userId: 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
        ),
      ]);
      final auth = SupabaseAuthSessionManager(
        anonKey: 'anon-key',
        transport: transport,
        store: store,
      );

      expect(
        await auth.signIn(email: 'owner@example.com', password: 'secret'),
        isTrue,
      );
      expect(auth.accessToken, 'access-1');
      expect((await store.read())?.refreshToken, 'refresh-1');

      expect(await auth.refresh(), isTrue);
      expect(auth.accessToken, 'access-2');
      expect(auth.session?.refreshToken, 'refresh-1');
      expect(
        transport.requests[1].path,
        '/auth/v1/token?grant_type=refresh_token',
      );
      expect(transport.requests[1].body, <String, Object?>{
        'refresh_token': 'refresh-1',
      });

      final restored = SupabaseAuthSessionManager(
        anonKey: 'anon-key',
        transport: _QueueTransport(<CoreHttpResponse>[]),
        store: store,
      );
      expect(await restored.restore(), isTrue);
      expect(restored.accessToken, 'access-2');
    },
  );

  test(
    'authenticated Core client refreshes once after a 401 and retries bearer',
    () async {
      final store = MemoryAuthSessionStore()
        ..session = AuthSession(
          accessToken: 'access-old',
          refreshToken: 'refresh-old',
          expiresAtUtc: DateTime.now().toUtc().add(const Duration(hours: 1)),
        );
      final authTransport = _QueueTransport(<CoreHttpResponse>[
        _authResponse(accessToken: 'access-new', refreshToken: 'refresh-new'),
      ]);
      final auth = SupabaseAuthSessionManager(
        anonKey: 'anon-key',
        transport: authTransport,
        store: store,
      );
      expect(await auth.restore(), isTrue);

      final delegate = _SequenceCoreClient(<ApiResult<Object?>>[
        ApiResult.failure(ApiError.fromStatusCode(401)),
        ApiResult<Object?>.success(<String, Object?>{'ok': true}),
      ]);
      final client = AuthenticatedCoreApiClient(
        delegate: delegate,
        session: auth,
      );
      final result = await client.fetch<Object?>(
        const ApiQuery<Object?>(
          path: '/v1/settings',
          metadata: ApiRequestMetadata(correlationId: 'corr-001'),
        ),
      );

      expect(result.isSuccess, isTrue);
      expect(delegate.metadata, hasLength(2));
      expect(delegate.metadata.first.accessToken, 'access-old');
      expect(delegate.metadata.last.accessToken, 'access-new');
    },
  );

  test('Core Today maps the authenticated daily-list contract', () async {
    final client = FakeCoreApiClient();
    client.respondWith<Object?>(
      '/v1/daily-lists/2026-08-28',
      ApiResult<Object?>.success(<String, Object?>{
        'items': <Object?>[
          <String, Object?>{
            'id': '11111111-1111-1111-1111-111111111111',
            'title': 'A paper',
            'authors': <String>['A. Author'],
            'arxiv_id': '2501.00001',
            'abstract_en': 'Original English abstract.',
            'abstract_id': 'Abstrak Indonesia.',
            'status': 'PENDING_TRIAGE',
          },
        ],
      }),
    );
    final repository = CoreTodayRepository(
      client: client,
      metadataFactory: ({String? idempotencyKey}) =>
          const ApiRequestMetadata(correlationId: 'corr-today'),
      nowUtc: () => DateTime.utc(2026, 8, 27, 20),
    );

    final result = await repository.refresh();

    expect(result.isSuccess, isTrue);
    expect(result.value?.papers.single.abstractSnippet, 'Abstrak Indonesia.');
    expect(result.value?.papers.single.status, PaperStatus.newPaper);
    expect(
      repository.findCached('11111111-1111-1111-1111-111111111111'),
      isNotNull,
    );
  });

  test(
    'Core Today falls back to English abstract when translation is unavailable',
    () async {
      final client = FakeCoreApiClient();
      client.respondWith<Object?>(
        '/v1/daily-lists/2026-08-28',
        ApiResult<Object?>.success(<String, Object?>{
          'items': <Object?>[
            <String, Object?>{
              'id': '11111111-1111-1111-1111-111111111111',
              'title': 'A paper',
              'authors': <String>['A. Author'],
              'arxiv_id': '2501.00001',
              'abstract_en': 'Original English abstract.',
              'abstract_id': 'Terjemahan lama yang tidak dipakai.',
              'translation_status': 'translation_unavailable',
              'status': 'PENDING_TRIAGE',
            },
          ],
        }),
      );
      final repository = CoreTodayRepository(
        client: client,
        metadataFactory: ({String? idempotencyKey}) =>
            const ApiRequestMetadata(correlationId: 'corr-today'),
      );

      final result = await repository.refresh(targetDate: '2026-08-28');

      expect(result.isSuccess, isTrue);
      expect(
        result.value?.papers.single.abstractSnippet,
        'Original English abstract.',
      );
      expect(
        result.value?.papers.single.translationStatus,
        'translation_unavailable',
      );
    },
  );

  test(
    'Core triage uses the legacy idempotency header and typed command',
    () async {
      final client = FakeCoreApiClient();
      client.respondWith<Object?>(
        '/v1/papers/11111111-1111-1111-1111-111111111111/triage',
        ApiResult<Object?>.success(<String, Object?>{}),
      );
      final outbox = CoreTriageOutbox(
        client: client,
        metadataFactory: ({String? idempotencyKey}) => ApiRequestMetadata(
          correlationId: 'corr-triage',
          idempotencyKey: idempotencyKey,
        ),
      );
      const mutation = TriageMutation(
        id: 'mutation-001',
        paperId: '11111111-1111-1111-1111-111111111111',
        action: TriageAction.accept,
        baseVersion: 1,
        interestScore: 8,
        scoreSource: 'manual',
        status: TriageMutationStatus.staged,
      );

      await outbox.stage(mutation);
      await outbox.release(mutation.id);

      expect(client.requests.single.headers['Idempotency-Key'], mutation.id);
      expect(client.requests.single.path, contains('/triage'));
      expect(outbox.pendingMutations, isEmpty);
    },
  );

  test('Core Library maps the paginated committed-report contract', () async {
    final client = FakeCoreApiClient();
    client.respondWith<Object?>(
      '/v1/reports?page_size=25',
      ApiResult<Object?>.success(<String, Object?>{
        'items': <Object?>[
          <String, Object?>{
            'id': '33333333-3333-3333-3333-333333333333',
            'paper_id': '11111111-1111-1111-1111-111111111111',
            'status': 'report_ready',
            'content_markdown': '# Committed report\n\nRingkasan aman.',
            'signal_refs': <String>[],
            'generated_at': '2026-08-28T00:00:00Z',
            'version': 1,
          },
        ],
        'next_cursor': null,
      }),
    );
    final api = CoreReportPipelineApi(client: client);
    final repository = CoreLibraryRepository(
      api: api,
      metadataFactory: ({String? idempotencyKey}) =>
          const ApiRequestMetadata(correlationId: 'corr-library'),
    );

    final result = await repository.fetchPage();

    expect(result.syncState.name, 'synced');
    expect(result.reports.single.title, 'Committed report');
    expect(result.reports.single.summary, 'Ringkasan aman.');
    expect(result.nextCursor, isNull);
  });

  test('runtime config accepts HTTPS and local development HTTP only', () {
    const production = ClientRuntimeConfig(
      coreApiBaseUrl: 'https://core.example.com',
      supabaseUrl: 'https://project.supabase.co',
      supabaseAnonKey: 'public-anon-key',
      androidApplicationId: 'com.example.app',
    );
    const invalid = ClientRuntimeConfig(
      coreApiBaseUrl: 'http://api.example.com',
      supabaseUrl: 'https://project.supabase.co',
      supabaseAnonKey: 'public-anon-key',
      androidApplicationId: 'com.example.app',
    );

    expect(production.isProductionReady, isTrue);
    expect(invalid.isProductionReady, isFalse);
    expect(invalid.validationError, contains('CORE_API_BASE_URL'));
  });

  test('production runtime requires an explicit Android application ID', () {
    const invalid = ClientRuntimeConfig(
      coreApiBaseUrl: 'https://core.example.com',
      supabaseUrl: 'https://project.supabase.co',
      supabaseAnonKey: 'public-anon-key',
      androidApplicationId: '',
    );

    expect(invalid.isProductionReady, isFalse);
    expect(invalid.validationError, contains('ANDROID_APPLICATION_ID'));
  });

  test('server-scoped resource routes stay behind an active session', () {
    const reportId = '33333333-3333-3333-3333-333333333333';
    final guard = RouteGuard();

    expect(
      guard
          .resolve(
            AppRoutes.report(reportId),
            const SessionState(
              isActive: true,
              allowServerScopedResources: true,
            ),
          )
          .kind,
      RouteDecisionKind.allow,
    );
    expect(
      guard
          .resolve(
            AppRoutes.report(reportId),
            const SessionState(
              isActive: false,
              allowServerScopedResources: true,
            ),
          )
          .kind,
      RouteDecisionKind.redirect,
    );
  });

  testWidgets('incomplete production config never opens fake onboarding', (
    tester,
  ) async {
    await tester.pumpWidget(
      const CortexResearchApp(
        session: SessionState(isActive: false, isSetupComplete: false),
        initialPath: AppRoutes.today,
        runtimeConfigurationError: 'CORE_API_BASE_URL belum dikonfigurasi.',
      ),
    );
    await tester.pumpAndSettle();

    expect(
      find.byKey(const ValueKey('production-config-unavailable')),
      findsOneWidget,
    );
    expect(find.text('CORE_API_BASE_URL belum dikonfigurasi.'), findsOneWidget);
    expect(
      find.text('Demo lokal: owner@example.com / password123'),
      findsNothing,
    );
  });
}

CoreHttpResponse _authResponse({
  required String accessToken,
  String? refreshToken,
  String? userId,
}) {
  return CoreHttpResponse(
    statusCode: 200,
    body: <String, Object?>{
      'access_token': accessToken,
      if (refreshToken != null) 'refresh_token': refreshToken,
      'expires_in': 3600,
      if (userId != null) 'user': <String, Object?>{'id': userId},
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
  final List<ApiRequestMetadata> metadata = <ApiRequestMetadata>[];

  @override
  Future<ApiResult<T>> fetch<T>(ApiQuery<T> query) async {
    metadata.add(query.metadata);
    return results.removeAt(0) as ApiResult<T>;
  }

  @override
  Future<ApiResult<T>> send<T>(ApiCommand<T> command) async {
    metadata.add(command.metadata);
    return results.removeAt(0) as ApiResult<T>;
  }
}
