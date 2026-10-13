// Purpose: verify triage honors training_help modes and translation fallback.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/features/core_workflows/core_workflow_repository.dart';
import 'package:cortex_research_client/features/core_workflows/core_workflow_screens.dart';
import 'support/fake_core_api_client.dart';

void main() {
  const paperId = '11111111-1111-1111-1111-111111111111';

  ApiRequestMetadata metadata({String? idempotencyKey}) => ApiRequestMetadata(
    correlationId: '22222222-2222-2222-2222-222222222222',
    idempotencyKey: idempotencyKey,
  );

  Map<String, Object?> paperPayload({String? translationStatus}) =>
      <String, Object?>{
        'id': paperId,
        'arxiv_id': '2401.12345',
        'title': 'Reliable Retrieval for Small Research Teams',
        'authors': <String>['A. Rahman', 'B. Lee'],
        'abstract_en': 'A practical study of retrieval quality.',
        'abstract_id': translationStatus == null
            ? 'Studi praktis kualitas retrieval.'
            : null,
        if (translationStatus != null) 'translation_status': translationStatus,
        'status': 'PENDING_TRIAGE',
        'version': 7,
        'updated_at': '2026-08-31T00:00:00Z',
      };

  Future<FakeCoreApiClient> pumpTriage(
    WidgetTester tester, {
    required ValueChanged<String> onReportRequested,
    bool trainingHelp = true,
    String? translationStatus,
  }) async {
    final client = FakeCoreApiClient()
      ..respondWith<Object?>(
        '/v1/papers/$paperId',
        ApiResult<Object?>.success(
          paperPayload(translationStatus: translationStatus),
        ),
      )
      ..respondWith<Object?>(
        '/v1/settings',
        ApiResult<Object?>.success(<String, Object?>{
          'personalization_config': <String, Object?>{
            'training_help': trainingHelp,
          },
        }),
      );
    final repository = CoreWorkflowRepository(
      client: client,
      metadataFactory: metadata,
    );
    await tester.pumpWidget(
      MaterialApp(
        home: CoreTriageWorkflowScreen(
          repository: repository,
          paperId: paperId,
          onReportRequested: onReportRequested,
        ),
      ),
    );
    await tester.pumpAndSettle();
    return client;
  }

  testWidgets('triage manual mode rejects an invalid score', (tester) async {
    await pumpTriage(tester, onReportRequested: (_) {});

    expect(
      find.text('Reliable Retrieval for Small Research Teams'),
      findsOneWidget,
    );
    expect(find.text('Studi praktis kualitas retrieval.'), findsOneWidget);
    expect(find.text('Manual scoring mode'), findsOneWidget);

    await tester.enterText(
      find.byKey(const ValueKey('core-triage-score')),
      '11',
    );
    await tester.tap(find.byKey(const ValueKey('core-triage-accept')));
    await tester.pumpAndSettle();

    expect(
      find.text('Enter an interest score from 1 to 10.'),
      findsNWidgets(2),
    );
  });

  testWidgets('triage manual mode submits the score and requests a report', (
    tester,
  ) async {
    String? requestedPaperId;
    final client = await pumpTriage(
      tester,
      onReportRequested: (value) => requestedPaperId = value,
    );
    client.respondWith<Object?>(
      '/v1/papers/$paperId/triage',
      ApiResult<Object?>.success(<String, Object?>{
        'paper_id': paperId,
        'action': 'accept',
        'version': 8,
      }),
    );

    await tester.enterText(
      find.byKey(const ValueKey('core-triage-score')),
      '8',
    );
    await tester.tap(find.byKey(const ValueKey('core-triage-accept')));
    await tester.pumpAndSettle();

    expect(requestedPaperId, paperId);
    final request = client.requests.last;
    expect(request.path, '/v1/papers/$paperId/triage');
    expect(request.headers['Idempotency-Key'], isNotEmpty);
    expect(request.body, containsPair('interest_score', 8));
    expect(request.body, containsPair('score_source', 'manual'));
  });

  testWidgets('triage proxy mode omits the score when training_help is off', (
    tester,
  ) async {
    final client = await pumpTriage(
      tester,
      onReportRequested: (_) {},
      trainingHelp: false,
    );
    client.respondWith<Object?>(
      '/v1/papers/$paperId/triage',
      ApiResult<Object?>.success(<String, Object?>{
        'paper_id': paperId,
        'action': 'defer',
        'version': 8,
      }),
    );

    expect(find.text('Automatic scoring mode'), findsOneWidget);
    expect(find.byKey(const ValueKey('core-triage-score')), findsNothing);

    await tester.tap(find.byKey(const ValueKey('core-triage-defer')));
    await tester.pumpAndSettle();

    final request = client.requests.last;
    expect(request.body, isNot(contains('interest_score')));
    expect(request.body, containsPair('score_source', 'llm_proxy'));
  });

  testWidgets('triage shows translation fallback and server undo token', (
    tester,
  ) async {
    final client = await pumpTriage(
      tester,
      onReportRequested: (_) {},
      translationStatus: 'translation_unavailable',
    );
    client.respondWith<Object?>(
      '/v1/papers/$paperId/triage',
      ApiResult<Object?>.success(<String, Object?>{
        'paper_id': paperId,
        'action': 'defer',
        'version': 8,
        'undo_token': 'server-signed-undo-token',
      }),
    );
    client.respondWith<Object?>(
      '/v1/papers/$paperId/triage/undo',
      ApiResult<Object?>.success(<String, Object?>{'ok': true}),
    );

    expect(
      find.text('A practical study of retrieval quality.'),
      findsOneWidget,
    );
    expect(
      find.text('Translation unavailable, showing English abstract'),
      findsOneWidget,
    );

    await tester.enterText(
      find.byKey(const ValueKey('core-triage-score')),
      '6',
    );
    await tester.tap(find.byKey(const ValueKey('core-triage-defer')));
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('core-triage-undo')), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('core-triage-undo')));
    await tester.pumpAndSettle();

    expect(client.requests.last.path, '/v1/papers/$paperId/triage/undo');
    expect(find.text('Decision undone.'), findsOneWidget);
  });
}
