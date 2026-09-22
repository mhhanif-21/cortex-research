import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/navigation/app_routes.dart';
import 'package:cortex_research_client/features/today/daily_list_history_screen.dart';
import 'package:cortex_research_client/features/today/today_models.dart';
import 'package:cortex_research_client/features/today/today_repository.dart';

void main() {
  testWidgets('DailyListHistoryScreen renders summary badges and paper statuses', (tester) async {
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
        TodaySnapshot(papers: papers, fetchedAtUtc: DateTime.utc(2026, 9, 20)),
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
              builder: (_) => const Scaffold(body: Text('Report Reader Screen')),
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
    expect(find.text('Deferred to Pending'), findsOneWidget);
    expect(find.text('Rejected'), findsOneWidget);
    expect(find.text('Skipped by AI (Not selected for report)'), findsOneWidget);

    // Verify Open Report button navigation
    expect(find.text('Open Report'), findsOneWidget);
    await tester.tap(find.text('Open Report'));
    await tester.pumpAndSettle();
    expect(find.text('Report Reader Screen'), findsOneWidget);
  });

  testWidgets('DailyListHistoryScreen renders empty state when no papers', (tester) async {
    final repository = FakeTodayRepository(
      refreshHandler: () async => ApiResult.success(
        TodaySnapshot(papers: const [], fetchedAtUtc: DateTime.utc(2026, 9, 20)),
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
    expect(find.text('No curated papers recorded for 2026-09-20.'), findsOneWidget);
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
