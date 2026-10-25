// Purpose: verify multi-select generate on Today list, limit, and status feedback.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/utils/date_time.dart';
import 'package:cortex_research_client/features/core_workflows/core_workflow_repository.dart';
import 'package:cortex_research_client/features/core_workflows/core_workflow_screens.dart';
import 'support/fake_core_api_client.dart';

void main() {
  const firstPaperId = '11111111-1111-1111-1111-111111111111';
  const secondPaperId = '22222222-2222-2222-2222-222222222222';
  const thirdPaperId = '33333333-3333-3333-3333-333333333333';

  ApiRequestMetadata metadata({String? idempotencyKey}) => ApiRequestMetadata(
    correlationId: '44444444-4444-4444-4444-444444444444',
    idempotencyKey: idempotencyKey,
  );

  String todayPath() =>
      '/v1/daily-lists/${jakartaDate(DateTime.now().toUtc())}';

  Map<String, Object?> paper({
    required String id,
    required String title,
    String status = 'PENDING_TRIAGE',
  }) {
    return <String, Object?>{
      'id': id,
      'arxiv_id': '2501.00001',
      'title': title,
      'authors': <String>['A. Rahman'],
      'abstract_en': 'A practical study.',
      'abstract_id': 'Studi praktis.',
      'status': status,
      'triage_state': 'offered',
      'version': 1,
      'updated_at': '2026-08-17T00:00:00Z',
    };
  }

  Future<void> pumpToday(
    WidgetTester tester,
    CoreWorkflowRepository repository,
  ) async {
    await tester.pumpWidget(
      MaterialApp(
        home: CoreTodayWorkflowScreen(
          repository: repository,
          onTriageRequested: (_) {},
          startInSelectionMode: true,
        ),
      ),
    );
    await tester.pumpAndSettle();
  }

  testWidgets('Today multi-select generates selected papers in one action', (
    tester,
  ) async {
    final client = FakeCoreApiClient()
      ..respondWith<Object?>(
        '/v1/settings',
        ApiResult<Object?>.success({'timezone': 'Asia/Jakarta'}),
      )
      ..respondWith<Object?>(
        todayPath(),
        ApiResult<Object?>.success(<String, Object?>{
          'can_select': true,
          'items': <Object?>[
            paper(id: firstPaperId, title: 'Paper One'),
            paper(id: secondPaperId, title: 'Paper Two'),
            paper(id: thirdPaperId, title: 'Paper Three'),
          ],
        }),
      )
      ..respondWith<Object?>(
        '${todayPath()}/generate',
        ApiResult<Object?>.success(<String, Object?>{
          'generated_count': 2,
          'skipped_count': 1,
          'generated_papers': <Object?>[],
        }),
      );
    final repository = CoreWorkflowRepository(
      client: client,
      metadataFactory: metadata,
    );
    await pumpToday(tester, repository);
    expect(find.textContaining('Select today’s offers ·'), findsOneWidget);
    await tester.tap(
      find.byKey(const ValueKey('core-today-select-$firstPaperId')),
    );
    await tester.tap(
      find.byKey(const ValueKey('core-today-select-$secondPaperId')),
    );
    await tester.pumpAndSettle();
    expect(find.text('2 selected'), findsOneWidget);

    // Daftar dimuat ulang setelah generate menampilkan status Processing.
    client.respondWith<Object?>(
      todayPath(),
      ApiResult<Object?>.success(<String, Object?>{
        'can_select': true,
        'items': <Object?>[
          paper(id: firstPaperId, title: 'Paper One', status: 'PROCESSING'),
          paper(id: secondPaperId, title: 'Paper Two', status: 'PROCESSING'),
          paper(id: thirdPaperId, title: 'Paper Three', status: 'OFFERED'),
        ],
      }),
    );

    await tester.tap(find.byKey(const ValueKey('core-today-generate')));
    await tester.pumpAndSettle();

    expect(find.textContaining('2 reports queued'), findsOneWidget);
    expect(find.textContaining('1 rejected by you'), findsOneWidget);
    expect(find.textContaining('skipped by AI'), findsNothing);
    expect(find.text('Processing'), findsNWidgets(2));

    final generateRequests = client.requests
        .where((request) => request.path.endsWith('/generate'))
        .toList(growable: false);
    expect(generateRequests, hasLength(1));
    expect(generateRequests.single.method, 'POST');
    expect(generateRequests.single.headers['X-Idempotency-Key'], isNotEmpty);
    final body = generateRequests.single.body! as Map<String, Object?>;
    expect(body['paper_ids'], <String>[firstPaperId, secondPaperId]);
    expect(
      client.requests
          .where((request) => request.method == 'GET')
          .map((request) => request.path),
      unorderedEquals([
        '/v1/settings',
        '/v1/dashboard/summary',
        todayPath(),
        '/v1/settings',
        '/v1/dashboard/summary',
        todayPath(),
      ]),
    );
  });

  test(
    'generateDailyReports rejects more than ten papers without a request',
    () async {
      final client = FakeCoreApiClient()
        ..respondWith<Object?>(
          '/v1/settings',
          ApiResult<Object?>.success({'timezone': 'Asia/Jakarta'}),
        );
      final repository = CoreWorkflowRepository(
        client: client,
        metadataFactory: metadata,
      );

      final result = await repository.generateDailyReports(
        localDate: '2026-09-20',
        paperIds: List<String>.generate(11, (index) => 'paper-$index'),
      );

      expect(result.isReady, isFalse);
      expect(result.state, CoreWorkflowState.validation);
      expect(client.requests, isEmpty);
    },
  );
}
