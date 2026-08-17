// Purpose: verify T03 cache-first loading, explicit sync states, and safe route navigation.

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/app.dart';
import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/navigation/app_routes.dart';
import 'package:cortex_research_client/features/today/today_models.dart';
import 'package:cortex_research_client/features/today/today_repository.dart';
import 'package:cortex_research_client/features/today/today_screen.dart';
import 'package:cortex_research_client/features/today/today_view_model.dart';

void main() {
  test('cache is visible before refresh completes', () async {
    final refreshCompleter = Completer<ApiResult<TodaySnapshot>>();
    final cached = TodayFixtures.papers();
    final repository = FakeTodayRepository(
      cachedPapers: cached,
      refreshHandler: () => refreshCompleter.future,
    );
    final viewModel = TodayViewModel(repository: repository);

    final loadFuture = viewModel.load();
    await Future<void>.delayed(Duration.zero);

    expect(viewModel.state.papers, hasLength(2));
    expect(viewModel.state.syncState, SyncState.stale);
    expect(viewModel.state.message, contains('Data lokal'));

    refreshCompleter.complete(
      ApiResult.success(
        TodaySnapshot(papers: cached, fetchedAtUtc: DateTime.utc(2026, 8, 17)),
      ),
    );
    await loadFuture;

    expect(viewModel.state.syncState, SyncState.synced);
    expect(repository.refreshCalls, 1);
  });

  test('refresh failure without cache becomes explicit failure state', () async {
    final repository = FakeTodayRepository(
      cachedPapers: const <DailyPaper>[],
      refreshHandler: () async => ApiResult<TodaySnapshot>.failure(ApiError.fromStatusCode(500)),
    );
    final viewModel = TodayViewModel(repository: repository);

    await viewModel.load();

    expect(viewModel.state.papers, isEmpty);
    expect(viewModel.state.syncState, SyncState.failure);
    expect(viewModel.state.message, contains('belum dapat dimuat'));
  });

  testWidgets('Today renders progress and navigates to guarded triage route', (tester) async {
    final observer = _RecordingNavigatorObserver();
    await tester.pumpWidget(
      CortexResearchApp(
        session: const SessionState(
          isActive: true,
          scopedResourceIds: <String>{TodayFixtures.firstPaperId},
        ),
        initialPath: AppRoutes.today,
        navigatorObservers: <NavigatorObserver>[observer],
      ),
    );
    await tester.pumpAndSettle();

    expect(find.textContaining('Progress triase: 1 dari 2 paper selesai ditriase'), findsOneWidget);
    expect(find.byKey(const ValueKey('paper-${TodayFixtures.firstPaperId}')), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('paper-${TodayFixtures.firstPaperId}')));
    await tester.pumpAndSettle();

    expect(observer.lastPushedRouteName, AppRoutes.triage(TodayFixtures.firstPaperId));
    expect(find.text('Reliable Retrieval for Small Research Teams'), findsOneWidget);
    expect(find.byKey(const ValueKey('triage-accept')), findsOneWidget);
    expect(find.byKey(const ValueKey('triage-reject')), findsOneWidget);
    expect(find.byKey(const ValueKey('triage-defer')), findsOneWidget);
  });

  testWidgets('Today paper card renders complete required metadata', (tester) async {
    await tester.pumpWidget(
      MaterialApp(
        home: TodayScreen(viewModel: TodayViewModel(repository: FakeTodayRepository())),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Reliable Retrieval for Small Research Teams'), findsOneWidget);
    expect(find.textContaining('A. Rahman, B. Lee'), findsOneWidget);
    expect(find.textContaining('A practical study of retrieval quality and evidence coverage.'), findsOneWidget);
    expect(find.text('Kategori: machine-learning'), findsOneWidget);
    expect(find.text('Sumber: https://arxiv.org/abs/2501.00001'), findsOneWidget);

    final semanticCard = tester.getSemantics(
      find.byKey(const ValueKey('paper-semantic-${TodayFixtures.firstPaperId}')),
    );
    expect(semanticCard.label, contains('kategori machine-learning'));
    expect(semanticCard.label, contains('tautan sumber https://arxiv.org/abs/2501.00001'));
  });

  testWidgets('Today shows offline banner while retaining cached papers', (tester) async {
    final repository = FakeTodayRepository(
      refreshHandler: () async => ApiResult<TodaySnapshot>.failure(ApiError.fromStatusCode(500)),
    );
    await tester.pumpWidget(
      MaterialApp(home: TodayScreen(viewModel: TodayViewModel(repository: repository))),
    );
    await tester.pumpAndSettle();

    expect(find.textContaining('Offline - data lokal ditampilkan'), findsOneWidget);
    expect(find.text('Reliable Retrieval for Small Research Teams'), findsOneWidget);
  });
}

class _RecordingNavigatorObserver extends NavigatorObserver {
  String? lastPushedRouteName;

  @override
  void didPush(Route<dynamic> route, Route<dynamic>? previousRoute) {
    lastPushedRouteName = route.settings.name;
    super.didPush(route, previousRoute);
  }
}
