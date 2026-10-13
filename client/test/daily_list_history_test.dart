import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/navigation/app_routes.dart';
import 'package:cortex_research_client/features/today/core_today_repository.dart';
import 'package:cortex_research_client/features/today/daily_list_history_screen.dart';
import 'package:cortex_research_client/features/today/today_models.dart';
import 'support/fake_core_api_client.dart';
import 'support/fake_repositories.dart';

void main() {
  testWidgets(
    'DailyListHistoryScreen renders summary badges and paper statuses',
    (tester) async {
      final papers = [
        const DailyPaper(
          id: 'paper-1',
          title: 'Accepted Paper Title',
          authors: 'Author A, Author B',
          topic: 'AI',
          abstractSnippet: 'This is the accepted paper abstract.',
          category: 'cs.ai',
          sourceUrl: 'https://arxiv.org/abs/2401.00001',
          status: PaperStatus.accepted,
          reportId: 'report-uuid-1',
        ),
        const DailyPaper(
          id: 'paper-2',
          title: 'Deferred Paper Title',
          authors: 'Author C',
          topic: 'ML',
          abstractSnippet: 'This is the deferred paper abstract.',
          category: 'cs.lg',
          sourceUrl: 'https://arxiv.org/abs/2401.00002',
          status: PaperStatus.deferred,
        ),
        const DailyPaper(
          id: 'paper-3',
          title: 'Rejected Paper Title',
          authors: 'Author D',
          topic: 'NLP',
          abstractSnippet: 'This is the rejected paper abstract.',
          category: 'cs.cl',
          sourceUrl: 'https://arxiv.org/abs/2401.00003',
          status: PaperStatus.rejected,
        ),
        const DailyPaper(
          id: 'paper-4',
          title: 'Skipped Paper Title',
          authors: 'Author E',
          topic: 'CV',
          abstractSnippet: 'This paper was skipped by AI.',
          category: 'cs.cv',
          sourceUrl: 'https://arxiv.org/abs/2401.00004',
          status: PaperStatus.newPaper,
        ),
      ];

      final repository = FakeTodayRepository(
        refreshHandler: () async => ApiResult.success(
          TodaySnapshot(
            papers: papers,
            fetchedAtUtc: DateTime.utc(2026, 9, 20),
          ),
        ),
      );

      tester.view.physicalSize = const Size(1080, 2400);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      final observer = _TestNavigatorObserver();

      await tester.pumpWidget(
        MaterialApp(
          navigatorObservers: [observer],
          onGenerateRoute: (settings) {
            if (settings.name == AppRoutes.report('report-uuid-1')) {
              return MaterialPageRoute<void>(
                settings: settings,
                builder: (_) =>
                    const Scaffold(body: Text('Report Reader Screen')),
              );
            }
            if (settings.name == AppRoutes.pending) {
              return MaterialPageRoute<void>(
                settings: settings,
                builder: (_) => const Scaffold(body: Text('Pending Screen')),
              );
            }
            return MaterialPageRoute<void>(
              settings: settings,
              builder: (_) => DailyListHistoryScreen(
                targetDate: '2026-09-20',
                repository: repository,
              ),
            );
          },
        ),
      );

      await tester.pumpAndSettle();

      // Verify Title & Subtitle
      expect(find.text('Daily Discovery'), findsOneWidget);
      expect(find.text('Curation date: 2026-09-20'), findsOneWidget);

      // Verify Summary Header Badges
      expect(find.text('1 Accepted'), findsOneWidget);
      expect(find.text('1 Deferred'), findsOneWidget);
      expect(find.text('1 Rejected'), findsOneWidget);
      expect(find.text('1 Skipped by AI'), findsOneWidget);

      // Verify Paper Titles
      expect(find.text('Accepted Paper Title'), findsOneWidget);
      expect(find.text('Deferred Paper Title'), findsOneWidget);
      expect(find.text('Rejected Paper Title'), findsOneWidget);
      expect(find.text('Skipped Paper Title'), findsOneWidget);

      // Verify Status labels
      expect(find.text('Accepted'), findsOneWidget);
      expect(find.text('Deferred'), findsOneWidget);
      expect(find.text('Rejected'), findsOneWidget);
      expect(find.text('Skipped by AI'), findsWidgets);

      // Verify Open Report button navigation
      expect(find.text('Open Report'), findsOneWidget);
      await tester.tap(find.text('Open Report'));
      await tester.pumpAndSettle();
      expect(find.text('Report Reader Screen'), findsOneWidget);
    },
  );

  testWidgets('DailyListHistoryScreen renders empty state when no papers', (
    tester,
  ) async {
    final repository = FakeTodayRepository(
      refreshHandler: () async => ApiResult.success(
        TodaySnapshot(
          papers: const [],
          fetchedAtUtc: DateTime.utc(2026, 9, 20),
        ),
      ),
    );

    await tester.pumpWidget(
      MaterialApp(
        home: DailyListHistoryScreen(
          targetDate: '2026-09-20',
          repository: repository,
        ),
      ),
    );

    await tester.pumpAndSettle();

    expect(find.text('No records found'), findsOneWidget);
    expect(
      find.text('No curated papers recorded for 2026-09-20.'),
      findsOneWidget,
    );
  });
  test(
    'Core Today keeps the English abstract when translation is unavailable',
    () async {
      final client = FakeCoreApiClient()
        ..respondWith<Object?>(
          '/v1/daily-lists/2026-09-20',
          ApiResult<Object?>.success(<String, Object?>{
            'items': <Object?>[
              <String, Object?>{
                'id': '12121212-1212-1212-1212-121212121212',
                'arxiv_id': '2501.00001',
                'title': 'Translated candidate',
                'authors': <String>['A. Author'],
                'abstract_en': 'English canonical abstract.',
                'abstract_id': 'Terjemahan usang yang tidak dipakai.',
                'translation_status': 'translation_unavailable',
                'status': 'PENDING_TRIAGE',
                'version': 1,
                'updated_at': '2026-09-20T00:00:00Z',
              },
            ],
          }),
        );
      final repository = CoreTodayRepository(
        client: client,
        metadataFactory: ({String? idempotencyKey}) =>
            const ApiRequestMetadata(correlationId: 'corr-history'),
      );

      final result = await repository.refresh(targetDate: '2026-09-20');

      expect(result.isSuccess, isTrue);
      expect(
        result.value?.papers.single.abstractSnippet,
        'English canonical abstract.',
      );
      expect(
        result.value?.papers.single.translationStatus,
        'translation_unavailable',
      );
    },
  );

  testWidgets(
    'DailyListHistoryScreen maps all nine backend statuses without FormatException',
    (tester) async {
      final items = <Map<String, Object?>>[
        _statusPaper(
          '11111111-1111-1111-1111-111111111111',
          'ACCEPTED',
          'selected',
        ),
        _statusPaper(
          '22222222-2222-2222-2222-222222222222',
          'REPORT_READY',
          'selected',
        ),
        _statusPaper(
          '33333333-3333-3333-3333-333333333333',
          'PROCESSING',
          'selected',
        ),
        _statusPaper(
          '44444444-4444-4444-4444-444444444444',
          'REJECTED',
          'skipped',
        ),
        _statusPaper(
          '55555555-5555-5555-5555-555555555555',
          'DEFERRED',
          'skipped',
        ),
        _statusPaper(
          '66666666-6666-6666-6666-666666666666',
          'REPORT_FAILED',
          'skipped',
        ),
        _statusPaper(
          '77777777-7777-7777-7777-777777777777',
          'OFFERED',
          'selected',
        ),
        _statusPaper(
          '88888888-8888-8888-8888-888888888888',
          'DISCOVERED',
          'offered',
        ),
        _statusPaper(
          '99999999-9999-9999-9999-999999999999',
          'PENDING_TRIAGE',
          'offered',
        ),
        _statusPaper(
          'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
          'UNKNOWN_STATUS',
          'offered',
        ),
      ];
      final client = FakeCoreApiClient()
        ..respondWith<Object?>(
          '/v1/daily-lists/2026-09-20',
          ApiResult<Object?>.success(<String, Object?>{'items': items}),
        );
      final repository = CoreTodayRepository(
        client: client,
        metadataFactory: ({String? idempotencyKey}) =>
            const ApiRequestMetadata(correlationId: 'corr-history'),
      );

      tester.view.physicalSize = const Size(1080, 6000);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);

      await tester.pumpWidget(
        MaterialApp(
          home: DailyListHistoryScreen(
            targetDate: '2026-09-20',
            repository: repository,
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('2 Accepted'), findsOneWidget);
      expect(find.text('1 Processing'), findsOneWidget);
      expect(find.text('1 Deferred'), findsOneWidget);
      expect(find.text('1 Rejected'), findsOneWidget);
      expect(find.text('1 Failed'), findsOneWidget);
      expect(find.text('1 Selected by AI'), findsOneWidget);
      expect(find.text('3 Skipped by AI'), findsOneWidget);

      expect(find.text('Accepted'), findsNWidgets(2));
      expect(find.text('Processing'), findsOneWidget);
      expect(find.text('Deferred'), findsOneWidget);
      expect(find.text('Rejected'), findsOneWidget);
      expect(find.text('Failed'), findsOneWidget);
      expect(find.text('Selected by AI'), findsOneWidget);
      expect(find.text('Skipped by AI'), findsNWidgets(3));
    },
  );
}

Map<String, Object?> _statusPaper(
  String id,
  String status,
  String triageState,
) {
  return <String, Object?>{
    'id': id,
    'arxiv_id': '2501.00001',
    'title': 'Paper $status',
    'authors': <String>['A. Author'],
    'abstract_en': 'English abstract.',
    'status': status,
    'triage_state': triageState,
    'report_id': status == 'REPORT_READY'
        ? 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb'
        : null,
    'version': 1,
    'updated_at': '2026-09-20T00:00:00Z',
  };
}

class _TestNavigatorObserver extends NavigatorObserver {
  String? lastPushedRoute;

  @override
  void didPush(Route<dynamic> route, Route<dynamic>? previousRoute) {
    lastPushedRoute = route.settings.name;
    super.didPush(route, previousRoute);
  }
}
