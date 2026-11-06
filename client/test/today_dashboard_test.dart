// Purpose: verify the Today dashboard, independent summary state, and date-safe selection.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/utils/date_time.dart';
import 'package:cortex_research_client/features/core_workflows/core_workflow_repository.dart';
import 'package:cortex_research_client/features/core_workflows/core_workflow_screens.dart';
import 'package:cortex_research_client/features/today/today_dashboard_screen.dart';
import 'support/fake_core_api_client.dart';

void main() {
  const paperId = '11111111-1111-1111-1111-111111111111';
  const correlationId = '22222222-2222-2222-2222-222222222222';
  final now = DateTime.utc(2026, 10, 12, 10);
  final today = jakartaDate(now);
  final yesterday = jakartaDate(now.subtract(const Duration(days: 1)));

  ApiRequestMetadata metadata({String? idempotencyKey}) => ApiRequestMetadata(
    correlationId: correlationId,
    idempotencyKey: idempotencyKey,
  );

  Map<String, Object?> summary({int count = 12}) => <String, Object?>{
    'total': 4,
    'research_metrics': <String, Object?>{
      'total_processed': 4,
      'reports_generated': 21,
      'rejected_by_user': 3,
      'selected_by_llm': 4,
      'skipped_by_llm': 5,
    },
    'status_counts': <String, Object?>{
      'discovered': 1,
      'offered': 2,
      'pending_triage': 3,
      'accepted': 4,
      'rejected': 5,
      'failed': 6,
      'deferred': 7,
      'processing': 8,
    },
    'arxiv_today': <String, Object?>{
      'data_status': 'fresh',
      'announcement_date': today,
      'local_date': today,
      'count': count,
      'updated_at': '2026-10-12T09:00:00Z',
      'timezone': 'Asia/Jakarta',
      'active': true,
      'categories': <Object?>[
        <String, Object?>{'category_code': 'cs.AI', 'count': 7},
        <String, Object?>{'category_code': 'cs.LG', 'count': 5},
      ],
    },
  };

  Map<String, Object?> paper() => <String, Object?>{
    'id': paperId,
    'arxiv_id': '2610.00001',
    'title': 'A Daily Research Offer',
    'authors': <String>['A. Author'],
    'abstract_en': 'A research abstract.',
    'status': 'PENDING_TRIAGE',
    'version': 1,
    'updated_at': '2026-10-11T00:00:00Z',
    'category_name': 'Computer Science',
  };

  testWidgets('dashboard renders five research metrics and arXiv breakdown', (
    tester,
  ) async {
    final client = FakeCoreApiClient()
      ..respondWith<Object?>(
        '/v1/settings',
        ApiResult<Object?>.success({'timezone': 'Asia/Jakarta'}),
      )
      ..respondWith<Object?>(
        '/v1/dashboard/summary',
        ApiResult<Object?>.success(summary()),
      )
      ..respondWith<Object?>(
        '/v1/daily-lists/$today',
        ApiResult<Object?>.success(<String, Object?>{
          'can_select': true,
          'items': <Object?>[paper()],
        }),
      );
    final repository = CoreWorkflowRepository(
      client: client,
      metadataFactory: metadata,
      nowUtc: () => now,
    );

    await tester.pumpWidget(
      MaterialApp(
        home: TodayDashboardScreen(
          repository: repository,
          onTriageRequested: (_) {},
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('All-time Research'), findsOneWidget);
    final previewTitle = tester.widget<Text>(
      find.text('A Daily Research Offer'),
    );
    expect(previewTitle.style?.fontSize, 16);
    expect(previewTitle.style?.height, 1.25);
    expect(find.text('Unique in\nreports'), findsOneWidget);
    expect(find.text('21'), findsWidgets);
    expect(find.text('Rejected by you'), findsOneWidget);
    expect(find.text('3'), findsWidgets);
    expect(find.text('Selected by LLM'), findsOneWidget);
    expect(find.text('4'), findsWidgets);
    expect(find.text('Skipped by LLM'), findsOneWidget);
    expect(find.text('5'), findsWidgets);
    expect(find.text('Total Papers Processed'), findsOneWidget);
    expect(find.text('4'), findsWidgets);
    expect(
      tester
          .getTopLeft(find.byKey(const ValueKey('today-daily-offers-summary')))
          .dy,
      greaterThan(tester.getTopLeft(find.text('All-time Research')).dy),
    );
    await tester.drag(
      find.byKey(const ValueKey('today-dashboard-scroll-view')),
      const Offset(0, -500),
    );
    await tester.pumpAndSettle();
    await tester.pumpAndSettle();
    expect(find.text('12 new papers'), findsOneWidget);
    expect(find.textContaining('Asia/Jakarta'), findsNothing);
    expect(find.text('cs.AI'), findsOneWidget);
    expect(find.text('cs.LG'), findsOneWidget);
    expect(find.text('arXiv data updated'), findsNothing);
    await tester.ensureVisible(find.textContaining('Today’s offers'));
    expect(find.textContaining('Today’s offers'), findsOneWidget);
    expect(find.textContaining('Computer Science'), findsOneWidget);
    client.respondWith<Object?>(
      '/v1/dashboard/summary',
      ApiResult<Object?>.success(summary(count: 13)),
    );
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pumpAndSettle();
    expect(find.text('13 new papers'), findsOneWidget);
    expect(find.text('12 new papers'), findsNothing);
  });

  testWidgets(
    'offer opens selection with fallback date and generates that date',
    (tester) async {
      final client = FakeCoreApiClient()
        ..respondWith<Object?>(
          '/v1/settings',
          ApiResult<Object?>.success({'timezone': 'Asia/Jakarta'}),
        )
        ..respondWith<Object?>(
          '/v1/dashboard/summary',
          ApiResult<Object?>.success(summary(count: 0)),
        )
        ..respondWith<Object?>(
          '/v1/daily-lists/$today',
          ApiResult<Object?>.success(<String, Object?>{
            'can_select': false,
            'items': const <Object?>[],
          }),
        )
        ..respondWith<Object?>(
          '/v1/daily-lists/$yesterday',
          ApiResult<Object?>.success(<String, Object?>{
            'can_select': true,
            'items': <Object?>[paper()],
          }),
        )
        ..respondWith<Object?>(
          '/v1/daily-lists/$yesterday/generate',
          ApiResult<Object?>.success(<String, Object?>{
            'generated_count': 1,
            'skipped_count': 0,
          }),
        );
      final repository = CoreWorkflowRepository(
        client: client,
        metadataFactory: metadata,
        nowUtc: () => now,
      );

      await tester.pumpWidget(_todayTestApp(repository));
      await tester.pumpAndSettle();
      expect(find.textContaining('list is not available yet'), findsNothing);
      expect(find.text(yesterday), findsOneWidget);

      expect(
        find.byKey(const ValueKey('today-open-daily-offers')),
        findsOneWidget,
      );
      await tester.scrollUntilVisible(
        find.byKey(const ValueKey('today-open-daily-offers')),
        180,
      );
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('today-open-daily-offers')));
      await tester.pumpAndSettle();
      expect(find.text('Select papers · $yesterday'), findsOneWidget);
      expect(find.text('0 selected'), findsOneWidget);
      await tester.binding.handlePopRoute();
      await tester.pumpAndSettle();
      await tester.scrollUntilVisible(
        find.textContaining('Today’s offers'),
        180,
      );
      expect(find.textContaining('Today’s offers'), findsOneWidget);
      await tester.scrollUntilVisible(
        find.byKey(const ValueKey('today-open-daily-offers')),
        180,
      );
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('today-open-daily-offers')));
      await tester.pumpAndSettle();
      await tester.tap(
        find.byKey(const ValueKey('core-today-select-$paperId')),
      );
      await tester.pumpAndSettle();
      expect(find.text('1 selected'), findsOneWidget);

      await tester.tap(find.byKey(const ValueKey('core-today-generate')));
      await tester.pumpAndSettle();
      expect(
        client.requests.any(
          (request) => request.path == '/v1/daily-lists/$yesterday/generate',
        ),
        isTrue,
      );
    },
  );

  testWidgets('summary failure does not hide valid daily offers', (
    tester,
  ) async {
    final client = FakeCoreApiClient()
      ..respondWith<Object?>(
        '/v1/settings',
        ApiResult<Object?>.success({'timezone': 'Asia/Jakarta'}),
      )
      ..respondWith<Object?>(
        '/v1/dashboard/summary',
        ApiResult<Object?>.failure(ApiError.fromStatusCode(503)),
      )
      ..respondWith<Object?>(
        '/v1/daily-lists/$today',
        ApiResult<Object?>.success(<String, Object?>{
          'can_select': true,
          'items': <Object?>[paper()],
        }),
      );
    final repository = CoreWorkflowRepository(
      client: client,
      metadataFactory: metadata,
      nowUtc: () => now,
    );

    await tester.pumpWidget(
      MaterialApp(
        home: TodayDashboardScreen(
          repository: repository,
          onTriageRequested: (_) {},
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Dashboard summary is unavailable.'), findsOneWidget);
    expect(find.textContaining('Computer Science'), findsOneWidget);
    expect(
      find.byKey(const ValueKey('today-open-daily-offers')),
      findsOneWidget,
    );
  });
}

Widget _todayTestApp(CoreWorkflowRepository repository) => MaterialApp(
  onGenerateRoute: (settings) {
    final route = settings.name ?? '';
    if (route.startsWith('/daily-lists/') && route.endsWith('/select')) {
      final date = route
          .substring('/daily-lists/'.length)
          .replaceFirst(RegExp(r'/select$'), '');
      return MaterialPageRoute<void>(
        settings: settings,
        builder: (_) => CoreTodayWorkflowScreen(
          repository: repository,
          onTriageRequested: (_) {},
          targetDate: date,
          startInSelectionMode: true,
        ),
      );
    }
    return MaterialPageRoute<void>(
      settings: settings,
      builder: (_) => TodayDashboardScreen(
        repository: repository,
        onTriageRequested: (_) {},
      ),
    );
  },
  home: TodayDashboardScreen(repository: repository, onTriageRequested: (_) {}),
);
