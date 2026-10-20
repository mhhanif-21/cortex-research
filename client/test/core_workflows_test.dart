import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/navigation/app_routes.dart';
import 'package:cortex_research_client/features/core_workflows/core_workflow_repository.dart';
import 'package:cortex_research_client/features/core_workflows/core_workflow_screens.dart';
import 'package:cortex_research_client/features/explore/core_explore_repository.dart';
import 'package:cortex_research_client/features/explore/explore_screen.dart';
import 'package:cortex_research_client/features/explore/explore_view_model.dart';
import 'package:cortex_research_client/features/pending/core_pending_repository.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_api.dart';
import 'support/fake_core_api_client.dart';

void main() {
  ApiRequestMetadata metadata({String? idempotencyKey}) => ApiRequestMetadata(
    correlationId: '11111111-1111-1111-1111-111111111111',
    idempotencyKey: idempotencyKey,
  );

  test(
    'manual Arxiv command contains no client scope and routes to Core',
    () async {
      final client = FakeCoreApiClient()
        ..respondWith<Object?>(
          '/v1/papers/manual',
          ApiResult<Object?>.success(<String, Object?>{
            'outcome': 'queued',
            'paper_id': '11111111-1111-1111-1111-111111111111',
            'job_id': '22222222-2222-2222-2222-222222222222',
            'resolved_revision': 'v1',
            'status': 'queued',
          }),
        );
      final repository = CoreWorkflowRepository(
        client: client,
        metadataFactory: metadata,
      );

      final result = await repository.submitManualArxiv(
        input: '2401.12345',
        withdrawnConfirmation: false,
        pipelineVersion: 'html_single_paper_v2',
      );

      expect(result.isReady, isTrue);
      expect(result.value?.outcome, 'queued');
      final request = client.requests.single;
      expect(request.path, '/v1/papers/manual');
      expect(request.headers['X-Idempotency-Key'], isNotEmpty);
      expect(request.body, <String, Object?>{
        'arxiv_input': '2401.12345',
        'withdrawn_confirmation': false,
        'pipeline_version': 'html_single_paper_v2',
      });
    },
  );

  test(
    'Pending reads durable deferred papers rather than Today cache',
    () async {
      final client = FakeCoreApiClient()
        ..respondWith<Object?>(
          '/v1/papers?status=deferred&page_size=100',
          ApiResult<Object?>.success(<String, Object?>{
            'items': <Object?>[
              <String, Object?>{
                'id': '11111111-1111-1111-1111-111111111111',
                'arxiv_id': '2401.12345',
                'title': 'Deferred paper',
                'authors': <String>['Author'],
                'abstract_en': 'Abstract',
                'status': 'DEFERRED',
                'updated_at': '2026-08-31T00:00:00Z',
              },
            ],
            'next_cursor': null,
          }),
        );
      final repository = CorePendingRepository(
        client: client,
        reportApi: CoreReportPipelineApi(client: client),
        metadataFactory: metadata,
      );

      final result = await repository.loadPending();

      expect(result.syncState.name, 'ready');
      expect(result.papers.single.paper.status.name, 'deferred');
      expect(
        client.requests.single.path,
        '/v1/papers?status=deferred&page_size=100',
      );
    },
  );

  test(
    'manual Arxiv not-found result is shown as input validation, not offline',
    () async {
      final client = FakeCoreApiClient()
        ..respondWith<Object?>(
          '/v1/papers/manual',
          ApiResult<Object?>.failure(ApiError.fromStatusCode(404)),
        );
      final repository = CoreWorkflowRepository(
        client: client,
        metadataFactory: metadata,
      );

      final result = await repository.submitManualArxiv(
        input: '2401.12345',
        withdrawnConfirmation: false,
        pipelineVersion: 'html_single_paper_v2',
      );

      expect(result.state, CoreWorkflowState.validation);
    },
  );

  test(
    'workflow triage uses actual paper version, proxy source, and server undo token',
    () async {
      const paperId = '11111111-1111-1111-1111-111111111111';
      final client = FakeCoreApiClient()
        ..respondWith<Object?>(
          '/v1/papers/$paperId',
          ApiResult<Object?>.success(<String, Object?>{
            'id': paperId,
            'arxiv_id': '2401.12345',
            'title': 'Paper',
            'authors': <String>['Author'],
            'abstract_en': 'Abstract',
            'status': 'PENDING_TRIAGE',
            'version': 7,
            'updated_at': '2026-08-31T00:00:00Z',
          }),
        )
        ..respondWith<Object?>(
          '/v1/papers/$paperId/triage',
          ApiResult<Object?>.success(<String, Object?>{
            'paper_id': paperId,
            'action': 'defer',
            'version': 8,
            'undo_token': 'server-signed-undo-token',
          }),
        );
      final repository = CoreWorkflowRepository(
        client: client,
        metadataFactory: metadata,
      );
      final paper = (await repository.loadPaper(paperId)).value!;

      final result = await repository.submitTriage(
        paper: paper,
        action: 'defer',
        useProxyScore: true,
      );

      expect(result.value?.undoToken, 'server-signed-undo-token');
      final request = client.requests.last;
      expect(request.headers['Idempotency-Key'], isNotEmpty);
      expect(request.body, containsPair('base_version', 7));
      expect(request.body, containsPair('score_source', 'llm_proxy'));
      expect(request.body, isNot(contains('interest_score')));
    },
  );

  test(
    'workflow training_help defaults to proxy when Core omits personalization',
    () async {
      final client = FakeCoreApiClient()
        ..respondWith<Object?>(
          '/v1/settings',
          ApiResult<Object?>.success(<String, Object?>{
            'timezone': 'Asia/Jakarta',
          }),
        );
      final repository = CoreWorkflowRepository(
        client: client,
        metadataFactory: metadata,
      );

      final result = await repository.loadTrainingHelp();

      expect(result.isReady, isTrue);
      expect(result.value, isFalse);
    },
  );

  testWidgets(
    'release navigation omits header audit action and retains manual Arxiv entry',
    (tester) async {
      final client = FakeCoreApiClient();
      final repository = CoreWorkflowRepository(
        client: client,
        metadataFactory: metadata,
      );
      await tester.pumpWidget(
        MaterialApp(
          home: CoreTodayWorkflowScreen(
            repository: repository,
            onTriageRequested: (_) {},
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.byKey(const ValueKey('audit-entry')), findsNothing);

      await tester.pumpWidget(
        MaterialApp(
          home: ExploreScreen(
            viewModel: ExploreViewModel(
              repository: CoreExploreRepository(
                client: client,
                metadataFactory: metadata,
              ),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Submit via arXiv ID / Link'), findsOneWidget);
    },
  );

  test('manual and audit routes require an authenticated setup session', () {
    final guard = RouteGuard();
    const session = SessionState(isActive: true, isSetupComplete: true);

    expect(
      guard.resolve(AppRoutes.manualArxiv, session).kind,
      RouteDecisionKind.allow,
    );
    expect(
      guard.resolve(AppRoutes.audit, session).kind,
      RouteDecisionKind.allow,
    );
    expect(
      guard
          .resolve(AppRoutes.manualArxiv, const SessionState(isActive: false))
          .kind,
      RouteDecisionKind.redirect,
    );
  });

  test(
    'manual preview parses translation metadata and version options',
    () async {
      final client = FakeCoreApiClient()
        ..respondWith<Object?>(
          '/v1/papers/preview',
          ApiResult<Object?>.success(<String, Object?>{
            'identifier': '2601.00021',
            'revision': 'v2',
            'title': 'Preview Paper',
            'authors': <String>['Author'],
            'abstract_en': 'English abstract.',
            'abstract_id': 'Abstrak Indonesia.',
            'translation_status': 'translation_pending',
            'version_options': <Map<String, Object?>>[
              <String, Object?>{'revision': 'v2', 'is_resolved': true},
              <String, Object?>{'revision': 'v1', 'is_resolved': false},
            ],
            'published_at': '2026-09-01T00:00:00Z',
            'withdrawn': false,
            'has_html_source': true,
            'existing_status': 'none',
          }),
        );
      final repository = CoreWorkflowRepository(
        client: client,
        metadataFactory: metadata,
      );

      final result = await repository.previewManualArxiv(
        input: '2601.00021',
        pipelineVersion: 'html_single_paper_v2',
      );

      final preview = result.value!;
      expect(preview.abstractId, 'Abstrak Indonesia.');
      expect(preview.translationStatus, 'translation_pending');
      expect(preview.versionOptions, hasLength(2));
      expect(preview.versionOptions.first.isResolved, isTrue);
      expect(preview.versionOptions.last.revision, 'v1');
    },
  );

  testWidgets(
    'manual preview renders translated abstract and inline version picker',
    (tester) async {
      final client = FakeCoreApiClient()
        ..respondWith<Object?>(
          '/v1/papers/preview',
          ApiResult<Object?>.success(<String, Object?>{
            'identifier': '2601.00021',
            'revision': 'v2',
            'title': 'Preview Paper',
            'authors': <String>['Author'],
            'abstract_en': 'English abstract.',
            'abstract_id': 'Abstrak Indonesia.',
            'translation_status': 'azure_translate',
            'version_options': <Map<String, Object?>>[
              <String, Object?>{'revision': 'v2', 'is_resolved': true},
              <String, Object?>{'revision': 'v1', 'is_resolved': false},
            ],
            'published_at': '2026-09-01T00:00:00Z',
            'withdrawn': false,
            'has_html_source': true,
            'existing_status': 'none',
          }),
        );
      final repository = CoreWorkflowRepository(
        client: client,
        metadataFactory: metadata,
      );
      await tester.pumpWidget(
        MaterialApp(home: ManualArxivScreen(repository: repository)),
      );

      await tester.enterText(
        find.byKey(const ValueKey('manual-arxiv-input')),
        '2601.00021',
      );
      await tester.tap(find.byKey(const ValueKey('manual-arxiv-submit')));
      await tester.pumpAndSettle();

      expect(
        find.byKey(const ValueKey('manual-arxiv-abstract-translated')),
        findsOneWidget,
      );
      expect(find.text('Abstrak Indonesia.'), findsOneWidget);
      expect(
        find.byKey(const ValueKey('manual-arxiv-abstract-english')),
        findsOneWidget,
      );
      expect(
        find.byKey(const ValueKey('manual-arxiv-version-picker')),
        findsOneWidget,
      );

      final picker = find.byKey(const ValueKey('manual-arxiv-version-picker'));
      await tester.ensureVisible(picker);
      await tester.pumpAndSettle();
      await tester.tap(find.text('v2 (selected)'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('v1').last);
      await tester.pumpAndSettle();

      expect(
        client.requests.last.body,
        containsPair('arxiv_input', '2601.00021v1'),
      );
    },
  );

  testWidgets('manual preview falls back to the English abstract with status', (
    tester,
  ) async {
    final client = FakeCoreApiClient()
      ..respondWith<Object?>(
        '/v1/papers/preview',
        ApiResult<Object?>.success(<String, Object?>{
          'identifier': '2601.00022',
          'revision': 'v1',
          'title': 'Pending Translation Paper',
          'authors': <String>['Author'],
          'abstract_en': 'English abstract.',
          'translation_status': 'translation_unavailable',
          'version_options': <Map<String, Object?>>[],
          'published_at': '2026-09-01T00:00:00Z',
          'withdrawn': false,
          'has_html_source': true,
          'existing_status': 'none',
        }),
      );
    final repository = CoreWorkflowRepository(
      client: client,
      metadataFactory: metadata,
    );
    await tester.pumpWidget(
      MaterialApp(home: ManualArxivScreen(repository: repository)),
    );

    await tester.enterText(
      find.byKey(const ValueKey('manual-arxiv-input')),
      '2601.00022',
    );
    await tester.tap(find.byKey(const ValueKey('manual-arxiv-submit')));
    await tester.pumpAndSettle();

    expect(
      find.byKey(const ValueKey('manual-arxiv-abstract-translated')),
      findsNothing,
    );
    expect(
      find.byKey(const ValueKey('manual-arxiv-translation-status')),
      findsOneWidget,
    );
    expect(find.textContaining('Terjemahan tidak tersedia'), findsOneWidget);
  });

  testWidgets(
    'manual submit success shows Add Submitted and links to Activity',
    (tester) async {
      final client = FakeCoreApiClient()
        ..respondWith<Object?>(
          '/v1/papers/preview',
          ApiResult<Object?>.success(<String, Object?>{
            'identifier': '2601.00030',
            'revision': 'v1',
            'title': 'Queued Paper',
            'authors': <String>['Author'],
            'abstract_en': 'English abstract.',
            'version_options': <Map<String, Object?>>[],
            'published_at': '2026-09-01T00:00:00Z',
            'withdrawn': false,
            'has_html_source': true,
            'existing_status': 'none',
          }),
        )
        ..respondWith<Object?>(
          '/v1/papers/manual',
          ApiResult<Object?>.success(<String, Object?>{
            'outcome': 'queued',
            'paper_id': '11111111-1111-1111-1111-111111111111',
            'job_id': '22222222-2222-2222-2222-222222222222',
            'resolved_revision': 'v1',
            'status': 'queued',
          }),
        );
      final repository = CoreWorkflowRepository(
        client: client,
        metadataFactory: metadata,
      );
      await tester.pumpWidget(
        MaterialApp(
          onGenerateRoute: (settings) => MaterialPageRoute<void>(
            builder: (_) =>
                const Scaffold(body: Text('Activity route reached')),
          ),
          home: ManualArxivScreen(repository: repository),
        ),
      );

      await tester.enterText(
        find.byKey(const ValueKey('manual-arxiv-input')),
        '2601.00030',
      );
      await tester.tap(find.byKey(const ValueKey('manual-arxiv-submit')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('manual-arxiv-generate')));
      await tester.pumpAndSettle();

      expect(find.text('1 report queued'), findsOneWidget);
      await tester.tap(
        find.byKey(const ValueKey('add-submitted-view-activity')),
      );
      await tester.pumpAndSettle();
      expect(find.text('Activity route reached'), findsOneWidget);
    },
  );

  test('release composition uses Core adapters without fake bindings', () {
    final main = File('lib/main.dart').readAsStringSync();
    final runtime = File(
      'lib/core/runtime/production_client_runtime.dart',
    ).readAsStringSync();

    expect(main, isNot(contains('Fake')));
    expect(main, isNot(contains('enableLocalFallback')));
    expect(runtime, contains('CoreWorkflowRepository('));
    expect(runtime, isNot(contains('Fake')));
    expect(runtime, isNot(contains('CoreTriageOutbox')));
  });
}
