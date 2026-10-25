// Purpose: verify canonical Today workflow loading, failure, and triage navigation.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/navigation/app_routes.dart';
import 'package:cortex_research_client/core/utils/date_time.dart';
import 'package:cortex_research_client/features/core_workflows/core_workflow_repository.dart';
import 'package:cortex_research_client/features/core_workflows/core_workflow_screens.dart';
import 'support/fake_core_api_client.dart';

void main() {
  const firstPaperId = '11111111-1111-1111-1111-111111111111';
  const secondPaperId = '22222222-2222-2222-2222-222222222222';

  ApiRequestMetadata metadata({String? idempotencyKey}) => ApiRequestMetadata(
    correlationId: '11111111-1111-1111-1111-111111111111',
    idempotencyKey: idempotencyKey,
  );

  Map<String, Object?> paper({
    required String id,
    required String title,
    String status = 'PENDING_TRIAGE',
  }) {
    return <String, Object?>{
      'id': id,
      'arxiv_id': '2501.00001',
      'title': title,
      'authors': <String>['A. Rahman', 'B. Lee'],
      'abstract_en': 'A practical study of retrieval quality.',
      'abstract_id': 'Studi praktis kualitas retrieval.',
      'status': status,
      'version': 1,
      'updated_at': '2026-08-17T00:00:00Z',
    };
  }

  String todayPath() =>
      '/v1/daily-lists/${jakartaDate(DateTime.now().toUtc())}';

  test('canonical Today repository maps the Core daily-list payload', () async {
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
            paper(id: secondPaperId, title: 'Paper Two', status: 'ACCEPTED'),
          ],
        }),
      );
    final repository = CoreWorkflowRepository(
      client: client,
      metadataFactory: metadata,
    );

    final result = await repository.loadToday();

    expect(result.isReady, isTrue);
    expect(result.value!.papers, hasLength(2));
    expect(result.value!.localDate, jakartaDate(DateTime.now().toUtc()));
    expect(result.value!.papers.first.title, 'Paper One');
    expect(result.value!.papers.first.authors, <String>['A. Rahman', 'B. Lee']);
    expect(
      result.value!.papers.first.abstractText,
      'Studi praktis kualitas retrieval.',
    );
    expect(result.value!.papers.last.status, 'accepted');
    expect(client.requests.map((request) => request.path), [
      '/v1/settings',
      todayPath(),
    ]);
  });

  testWidgets('daily selection without eligibility remains read-only', (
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
          'items': <Object?>[
            paper(id: firstPaperId, title: 'Paper One'),
            paper(id: secondPaperId, title: 'Paper Two'),
          ],
        }),
      );
    final repository = CoreWorkflowRepository(
      client: client,
      metadataFactory: metadata,
    );
    String? selectedPaperId;

    await tester.pumpWidget(
      MaterialApp(
        home: CoreTodayWorkflowScreen(
          repository: repository,
          onTriageRequested: (paperId) => selectedPaperId = paperId,
          startInSelectionMode: true,
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.textContaining('Select today’s offers ·'), findsOneWidget);
    expect(
      find.byKey(const ValueKey('core-today-card-$firstPaperId')),
      findsOneWidget,
    );

    expect(find.byKey(const ValueKey('daily-list-read-only')), findsOneWidget);
    expect(
      find.byKey(const ValueKey('core-today-review-$firstPaperId')),
      findsNothing,
    );
    expect(selectedPaperId, isNull);
  });

  testWidgets('Today card shows category, topic, and translation notice', (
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
          'items': <Object?>[
            paper(id: firstPaperId, title: 'Paper One')
              ..addAll(<String, Object?>{
                'category': 'cs.AI',
                'topic': 'Information Retrieval',
                'translation_status': 'translation_pending',
              }),
          ],
        }),
      );
    final repository = CoreWorkflowRepository(
      client: client,
      metadataFactory: metadata,
    );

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

    expect(find.text('cs.AI'), findsOneWidget);
    expect(find.text('Information Retrieval'), findsOneWidget);
    expect(
      find.text('Translation pending, showing English abstract'),
      findsOneWidget,
    );
  });

  testWidgets('Today surfaces an explicit failure state without cache', (
    tester,
  ) async {
    final client = FakeCoreApiClient()
      ..respondWith<Object?>(
        '/v1/settings',
        ApiResult<Object?>.success({'timezone': 'Asia/Jakarta'}),
      );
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

    expect(find.text('Offers unavailable'), findsOneWidget);
    expect(
      find.byKey(const ValueKey('today-dashboard-scroll-view')),
      findsOneWidget,
    );
  });

  testWidgets('Today empty state quick actions navigate to their routes', (
    tester,
  ) async {
    final fixedNow = DateTime.utc(2026, 8, 17, 12);
    String dailyListPath(DateTime value) =>
        '/v1/daily-lists/${jakartaDate(value)}';
    final client = FakeCoreApiClient()
      ..respondWith<Object?>(
        '/v1/settings',
        ApiResult<Object?>.success({'timezone': 'Asia/Jakarta'}),
      )
      ..respondWith<Object?>(
        dailyListPath(fixedNow),
        ApiResult<Object?>.success(<String, Object?>{'items': <Object?>[]}),
      )
      ..respondWith<Object?>(
        dailyListPath(fixedNow.subtract(const Duration(days: 1))),
        ApiResult<Object?>.success(<String, Object?>{'items': <Object?>[]}),
      );
    final repository = CoreWorkflowRepository(
      client: client,
      metadataFactory: metadata,
      nowUtc: () => fixedNow,
    );
    final observer = _TestNavigatorObserver();

    await tester.pumpWidget(
      MaterialApp(
        navigatorObservers: <NavigatorObserver>[observer],
        onGenerateRoute: (settings) => MaterialPageRoute<void>(
          settings: settings,
          builder: (_) => settings.name == AppRoutes.today
              ? CoreTodayWorkflowScreen(
                  repository: repository,
                  onTriageRequested: (_) {},
                )
              : const Scaffold(body: Text('destination')),
        ),
        initialRoute: AppRoutes.today,
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('No offers today'), findsWidgets);
    final targets = <String, String>{
      'Open Activity': AppRoutes.pending,
      'Explore new papers': AppRoutes.explore,
      'Open Library': AppRoutes.library,
    };
    for (final entry in targets.entries) {
      await tester.tap(find.text(entry.key));
      await tester.pumpAndSettle();
      expect(observer.lastPushedRoute, entry.value);
      tester.state<NavigatorState>(find.byType(Navigator)).pop();
      await tester.pumpAndSettle();
    }
  });
}

class _TestNavigatorObserver extends NavigatorObserver {
  String? lastPushedRoute;

  @override
  void didPush(Route<dynamic> route, Route<dynamic>? previousRoute) {
    lastPushedRoute = route.settings.name;
    super.didPush(route, previousRoute);
  }
}
