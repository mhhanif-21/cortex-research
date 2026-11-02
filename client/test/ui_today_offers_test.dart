// Memverifikasi layar Today/Offers pada enam kombinasi tema dan seluruh state.
// Skenario mencakup empty, batas sepuluh pilihan, generate sukses dan gagal, read-only, teks besar, dan Review.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/features/core_workflows/core_workflow_repository.dart';
import 'package:cortex_research_client/features/core_workflows/core_workflow_screens.dart';

import 'support/fake_core_api_client.dart';
import 'support/theme_conformance.dart';

void main() {
  const localDate = '2026-10-12';
  const firstPaperId = '11111111-1111-1111-1111-111111111111';
  const secondPaperId = '22222222-2222-2222-2222-222222222222';

  ApiRequestMetadata metadata({String? idempotencyKey}) => ApiRequestMetadata(
    correlationId: '11111111-1111-1111-1111-111111111111',
    idempotencyKey: idempotencyKey,
  );

  Map<String, Object?> summaryPayload() => <String, Object?>{
    'total': 3,
    'research_metrics': <String, Object?>{
      'reports_generated': 5,
      'rejected_by_user': 1,
      'selected_by_llm': 2,
      'skipped_by_llm': 3,
    },
    'status_counts': <String, Object?>{
      'discovered': 1,
      'offered': 1,
      'pending_triage': 1,
      'accepted': 1,
      'rejected': 1,
      'failed': 0,
      'deferred': 0,
      'processing': 0,
    },
    'arxiv_today': <String, Object?>{
      'local_date': localDate,
      'count': 3,
      'updated_at': '2026-10-12T09:00:00Z',
      'timezone': 'Asia/Jakarta',
      'active': true,
      'categories': <Object?>[
        <String, Object?>{'category_code': 'cs.AI', 'count': 3},
      ],
    },
  };

  Map<String, Object?> paper(
    String id,
    String title, {
    String status = 'PENDING_TRIAGE',
  }) => <String, Object?>{
    'id': id,
    'arxiv_id': '2610.00001',
    'title': title,
    'authors': <String>['A. Author'],
    'abstract_en': 'A research abstract.',
    'abstract_id': 'Abstrak riset.',
    'status': status,
    'triage_state': 'offered',
    'category': 'cs.AI',
    'topic': 'Information Retrieval',
    'version': 1,
    'updated_at': '2026-10-11T00:00:00Z',
  };

  CoreWorkflowRepository buildRepository(FakeCoreApiClient client) =>
      CoreWorkflowRepository(
        client: client,
        metadataFactory: metadata,
        nowUtc: () => DateTime.utc(2026, 10, 12, 10),
      );

  Widget todayScreen(
    CoreWorkflowRepository repository, {
    bool selection = false,
    bool confirm = false,
    ValueChanged<String>? onTriage,
  }) => CoreTodayWorkflowScreen(
    repository: repository,
    onTriageRequested: onTriage ?? (_) {},
    targetDate: localDate,
    startInSelectionMode: selection,
    confirmBeforeGenerate: confirm,
  );

  testWidgets('today offers renders on all six theme combinations', (
    tester,
  ) async {
    final client = FakeCoreApiClient()
      ..respondWith<Object?>(
        '/v1/daily-lists/$localDate',
        ApiResult<Object?>.success(<String, Object?>{
          'can_select': true,
          'items': <Object?>[paper(firstPaperId, 'Paper One')],
        }),
      )
      ..respondWith<Object?>(
        '/v1/dashboard/summary',
        ApiResult<Object?>.success(summaryPayload()),
      );
    final repository = buildRepository(client);

    await pumpForAllThemes(
      tester,
      (context) => todayScreen(repository, selection: true),
    );
    final paperTitle = tester.widget<Text>(find.text('Paper One'));
    expect(paperTitle.style?.fontSize, 18);
    expect(paperTitle.style?.height, 1.25);
    final heading = tester.widget<Text>(find.text('Today’s offers'));
    expect(heading.style?.fontSize, 32);
    expect(heading.style?.height, 1.05);
  });

  testWidgets('today offers selection view does not overflow at text scale', (
    tester,
  ) async {
    final client = FakeCoreApiClient()
      ..respondWith<Object?>(
        '/v1/daily-lists/$localDate',
        ApiResult<Object?>.success(<String, Object?>{
          'can_select': true,
          'items': <Object?>[
            paper(firstPaperId, 'Paper One'),
            paper(secondPaperId, 'Paper Two'),
          ],
        }),
      )
      ..respondWith<Object?>(
        '/v1/dashboard/summary',
        ApiResult<Object?>.success(summaryPayload()),
      );
    final repository = buildRepository(client);

    for (final width in [320.0, 600.0]) {
      await pumpForAllThemes(
        tester,
        (context) => todayScreen(repository, selection: true),
        size: Size(width, 844),
        textScale: 1.3,
      );
    }
  });

  testWidgets('today shows the empty offers state with quick actions', (
    tester,
  ) async {
    final client = FakeCoreApiClient()
      ..respondWith<Object?>(
        '/v1/daily-lists/$localDate',
        ApiResult<Object?>.success(<String, Object?>{'items': <Object?>[]}),
      )
      ..respondWith<Object?>(
        '/v1/dashboard/summary',
        ApiResult<Object?>.success(summaryPayload()),
      );
    final repository = buildRepository(client);

    await tester.pumpWidget(MaterialApp(home: todayScreen(repository)));
    await tester.pumpAndSettle();

    await tester.scrollUntilVisible(find.text('No offers today'), 180);
    expect(find.text('No offers today'), findsOneWidget);
    expect(find.text('Explore new papers'), findsOneWidget);
    expect(find.text('Open Activity'), findsOneWidget);
    expect(find.text('Open Library'), findsOneWidget);
  });

  testWidgets('today caps the selectable offer list at ten papers', (
    tester,
  ) async {
    final client = FakeCoreApiClient()
      ..respondWith<Object?>(
        '/v1/daily-lists/$localDate',
        ApiResult<Object?>.success(<String, Object?>{
          'can_select': true,
          'items': <Object?>[
            for (var index = 1; index <= 11; index++)
              paper(
                '${index.toString().padLeft(8, '0')}-1111-1111-1111-111111111111',
                'Paper $index',
              ),
          ],
        }),
      )
      ..respondWith<Object?>(
        '/v1/dashboard/summary',
        ApiResult<Object?>.success(summaryPayload()),
      );
    final repository = buildRepository(client);

    await tester.pumpWidget(
      MaterialApp(home: todayScreen(repository, selection: true)),
    );
    await tester.pumpAndSettle();

    expect(find.text('Select papers · $localDate'), findsOneWidget);
    expect(find.text('Paper 10'), findsOneWidget);
    expect(find.text('Paper 11'), findsNothing);
    expect(find.byType(Checkbox), findsNWidgets(10));
  });

  testWidgets('today selection is read-only when the list is closed', (
    tester,
  ) async {
    final client = FakeCoreApiClient()
      ..respondWith<Object?>(
        '/v1/daily-lists/$localDate',
        ApiResult<Object?>.success(<String, Object?>{
          'can_select': false,
          'items': <Object?>[paper(firstPaperId, 'Paper One')],
        }),
      )
      ..respondWith<Object?>(
        '/v1/dashboard/summary',
        ApiResult<Object?>.success(summaryPayload()),
      );
    final repository = buildRepository(client);

    await tester.pumpWidget(
      MaterialApp(home: todayScreen(repository, selection: true)),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('daily-list-read-only')), findsOneWidget);
    expect(find.byKey(const ValueKey('core-today-generate')), findsNothing);
    expect(
      tester.widget<Checkbox>(find.byType(Checkbox).first).onChanged,
      isNull,
    );
  });

  testWidgets('today multi-select generate reports success message', (
    tester,
  ) async {
    final client = FakeCoreApiClient()
      ..respondWith<Object?>(
        '/v1/daily-lists/$localDate',
        ApiResult<Object?>.success(<String, Object?>{
          'can_select': true,
          'items': <Object?>[
            paper(firstPaperId, 'Paper One'),
            paper(secondPaperId, 'Paper Two'),
          ],
        }),
      )
      ..respondWith<Object?>(
        '/v1/dashboard/summary',
        ApiResult<Object?>.success(summaryPayload()),
      )
      ..respondWith<Object?>(
        '/v1/daily-lists/$localDate/generate',
        ApiResult<Object?>.success(<String, Object?>{
          'generated_count': 2,
          'skipped_count': 0,
          'generated_papers': <Object?>[],
        }),
      );
    final repository = buildRepository(client);

    await tester.pumpWidget(
      MaterialApp(home: todayScreen(repository, selection: true)),
    );
    await tester.pumpAndSettle();

    await tester.tap(
      find.byKey(const ValueKey('core-today-select-$firstPaperId')),
    );
    await tester.tap(
      find.byKey(const ValueKey('core-today-select-$secondPaperId')),
    );
    await tester.pumpAndSettle();
    expect(find.text('2 selected'), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('core-today-generate')));
    await tester.pumpAndSettle();

    expect(find.textContaining('2 reports queued'), findsOneWidget);
  });

  testWidgets('today generate failure shows the repository message', (
    tester,
  ) async {
    final client = FakeCoreApiClient()
      ..respondWith<Object?>(
        '/v1/daily-lists/$localDate',
        ApiResult<Object?>.success(<String, Object?>{
          'can_select': true,
          'items': <Object?>[paper(firstPaperId, 'Paper One')],
        }),
      )
      ..respondWith<Object?>(
        '/v1/dashboard/summary',
        ApiResult<Object?>.success(summaryPayload()),
      )
      ..respondWith<Object?>(
        '/v1/daily-lists/$localDate/generate',
        ApiResult<Object?>.failure(
          const ApiError(
            kind: ApiErrorKind.server,
            statusCode: 503,
            message: 'Generation service is unavailable.',
          ),
        ),
      );
    final repository = buildRepository(client);

    await tester.pumpWidget(
      MaterialApp(home: todayScreen(repository, selection: true)),
    );
    await tester.pumpAndSettle();

    await tester.tap(
      find.byKey(const ValueKey('core-today-select-$firstPaperId')),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('core-today-generate')));
    await tester.pumpAndSettle();

    expect(find.text('Generation service is unavailable.'), findsOneWidget);
  });

  testWidgets('today Review action requests triage for the paper', (
    tester,
  ) async {
    final client = FakeCoreApiClient()
      ..respondWith<Object?>(
        '/v1/daily-lists/$localDate',
        ApiResult<Object?>.success(<String, Object?>{
          'can_select': true,
          'items': <Object?>[paper(firstPaperId, 'Paper One')],
        }),
      )
      ..respondWith<Object?>(
        '/v1/dashboard/summary',
        ApiResult<Object?>.success(summaryPayload()),
      );
    final repository = buildRepository(client);
    String? requestedPaperId;

    await tester.pumpWidget(
      MaterialApp(
        home: todayScreen(
          repository,
          selection: true,
          onTriage: (paperId) => requestedPaperId = paperId,
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(
      find.byKey(const ValueKey('core-today-review-$firstPaperId')),
    );
    await tester.pumpAndSettle();

    expect(requestedPaperId, firstPaperId);
  });
}
