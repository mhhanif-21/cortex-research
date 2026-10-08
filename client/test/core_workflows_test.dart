import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/api/fake_core_api_client.dart';
import 'package:cortex_research_client/core/navigation/app_routes.dart';
import 'package:cortex_research_client/core/widgets/primary_navigation_shell.dart';
import 'package:cortex_research_client/features/core_workflows/core_workflow_repository.dart';
import 'package:cortex_research_client/features/pending/core_pending_repository.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_api.dart';

void main() {
  ApiRequestMetadata metadata({String? idempotencyKey}) => ApiRequestMetadata(
    correlationId: '11111111-1111-1111-1111-111111111111',
    idempotencyKey: idempotencyKey,
  );

  test('manual Arxiv command contains no client scope and routes to Core', () async {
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
  });

  test('Pending reads durable deferred papers rather than Today cache', () async {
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
    expect(client.requests.single.path, '/v1/papers?status=deferred&page_size=100');
  });

  test('manual Arxiv not-found result is shown as input validation, not offline', () async {
    final client = FakeCoreApiClient()
      ..respondWith<Object?>(
        '/v1/papers/manual',
        ApiResult<Object?>.failure(ApiError.fromStatusCode(404)),
      );
    final repository = CoreWorkflowRepository(client: client, metadataFactory: metadata);

    final result = await repository.submitManualArxiv(
      input: '2401.12345',
      withdrawnConfirmation: false,
      pipelineVersion: 'html_single_paper_v2',
    );

    expect(result.state, CoreWorkflowState.validation);
  });

  test('workflow triage uses actual paper version, proxy source, and server undo token', () async {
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
    final repository = CoreWorkflowRepository(client: client, metadataFactory: metadata);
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
    expect(request.body, containsPair('score_source', 'proxy'));
  });

  testWidgets('release navigation exposes visible manual Arxiv and audit actions', (tester) async {
    var manualCalls = 0;
    var auditCalls = 0;
    await tester.pumpWidget(
      MaterialApp(
        home: PrimaryNavigationShell(
          currentPath: AppRoutes.today,
          onNotificationsRequested: () {},
          onManualArxivRequested: () => manualCalls += 1,
          onAuditRequested: () => auditCalls += 1,
          child: const Scaffold(body: Text('Today')),
        ),
      ),
    );

    await tester.tap(find.byKey(const ValueKey('manual-arxiv-entry')));
    await tester.tap(find.byKey(const ValueKey('audit-entry')));
    expect(manualCalls, 1);
    expect(auditCalls, 1);
  });

  test('manual and audit routes require an authenticated setup session', () {
    final guard = RouteGuard();
    const session = SessionState(isActive: true, isSetupComplete: true);

    expect(guard.resolve(AppRoutes.manualArxiv, session).kind, RouteDecisionKind.allow);
    expect(guard.resolve(AppRoutes.audit, session).kind, RouteDecisionKind.allow);
    expect(
      guard.resolve(AppRoutes.manualArxiv, const SessionState(isActive: false)).kind,
      RouteDecisionKind.redirect,
    );
  });

  test('release composition uses Core adapters and disables local fallback', () {
    final main = File('lib/main.dart').readAsStringSync();
    final runtime = File(
      'lib/core/runtime/production_client_runtime.dart',
    ).readAsStringSync();

    expect(main, contains('enableLocalFallback: false'));
    expect(runtime, contains('CoreWorkflowRepository('));
    expect(runtime, isNot(contains('Fake')));
    expect(runtime, isNot(contains('CoreTriageOutbox')));
  });
}
