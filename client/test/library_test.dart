// Purpose: verify S6-T06 combined filtering, local-first loading, report routing, and rating.

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/app.dart';
import 'package:cortex_research_client/core/navigation/app_routes.dart';
import 'package:cortex_research_client/features/library/library_models.dart';
import 'package:cortex_research_client/features/library/library_screen.dart';
import 'package:cortex_research_client/features/library/library_view_model.dart';

void main() {
  final reports = LibraryFixtures.reports();

  test('all six filters combine as an intersection', () {
    final result = LibraryFilterEngine.apply(
      reports,
      LibraryFilters(
        keyword: 'retrieval',
        category: 'machine-learning',
        relevanceTag: 'retrieval',
        contributionType: 'method',
        dateFromUtc: DateTime.utc(2026, 8, 17),
        dateToUtc: DateTime.utc(2026, 8, 17),
        minimumRating: 9,
      ),
    );

    expect(result.map((report) => report.id), <String>[reports.first.id]);
  });

  test('clear all filters restores the unfiltered list', () async {
    final viewModel = LibraryViewModel(
      repository: FakeLibraryRepository(cachedReports: reports),
    );
    await viewModel.load();
    viewModel.setFilters(const LibraryFilters(category: 'machine-learning'));
    expect(viewModel.state.reports, hasLength(2));

    viewModel.clearFilters();

    expect(viewModel.state.reports, hasLength(3));
    expect(viewModel.state.filters.isActive, isFalse);
    viewModel.dispose();
  });

  test('cached library is visible before refresh completes', () async {
    final completer = Completer<LibraryRefreshResult>();
    final viewModel = LibraryViewModel(
      repository: FakeLibraryRepository(
        cachedReports: reports,
        refreshHandler: () => completer.future,
      ),
    );

    final loadFuture = viewModel.load();
    await Future<void>.delayed(Duration.zero);

    expect(viewModel.state.reports, hasLength(3));
    expect(viewModel.state.syncState, LibrarySyncState.stale);

    completer.complete(LibraryRefreshResult.success(reports));
    await loadFuture;
    expect(viewModel.state.syncState, LibrarySyncState.synced);
    viewModel.dispose();
  });

  test('cached library remains visible after refresh failure', () async {
    final viewModel = LibraryViewModel(
      repository: FakeLibraryRepository(
        cachedReports: reports,
        refreshHandler: () async =>
            LibraryRefreshResult.failure('Refresh gagal; cache lokal dipakai.'),
      ),
    );

    await viewModel.load();
    viewModel.setFilters(const LibraryFilters(category: 'machine-learning'));

    expect(viewModel.state.reports, hasLength(2));
    expect(viewModel.state.syncState, LibrarySyncState.failure);
    expect(viewModel.state.message, 'Refresh gagal; cache lokal dipakai.');
    expect(viewModel.state.filters.category, 'machine-learning');
    viewModel.dispose();
  });

  test('rating validates range and handles saved/conflict outcomes', () async {
    final ratedIds = <String>[];
    final viewModel = LibraryViewModel(
      repository: FakeLibraryRepository(
        cachedReports: reports,
        ratingHandler: (reportId, rating) async {
          ratedIds.add('$reportId:$rating');
          return reportId == reports.first.id
              ? RatingOutcome.saved()
              : RatingOutcome.conflict();
        },
      ),
    );
    await viewModel.load();

    await viewModel.rateReport(reports.first.id, 11);
    expect(ratedIds, isEmpty);
    expect(viewModel.state.message, contains('1 dan 10'));

    await viewModel.rateReport(reports.first.id, 8);
    expect(ratedIds, <String>['${reports.first.id}:8']);
    expect(viewModel.state.reports.first.rating, 8);

    await viewModel.rateReport(reports[1].id, 6);
    expect(viewModel.state.message, contains('bentrok'));
    viewModel.dispose();
  });

  testWidgets(
    'library renders result count, active chips, and offline status',
    (tester) async {
      final viewModel = LibraryViewModel(
        repository: FakeLibraryRepository(
          cachedReports: reports,
          refreshHandler: () async =>
              LibraryRefreshResult.offline(reports: reports),
        ),
      );
      await tester.pumpWidget(
        MaterialApp(home: LibraryScreen(viewModel: viewModel)),
      );
      await tester.pumpAndSettle();

      expect(find.byKey(const ValueKey('library-search')), findsOneWidget);
      expect(
        find.byKey(const ValueKey('library-filter-button')),
        findsOneWidget,
      );
      expect(
        find.byKey(
          const ValueKey(
            'library-card-${'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'}',
          ),
        ),
        findsOneWidget,
      );
      expect(find.text('Luring - 3 hasil lokal ditampilkan.'), findsOneWidget);

      await tester.enterText(
        find.byKey(const ValueKey('library-search')),
        'retrieval',
      );
      await tester.pump();
      expect(
        find.byKey(const ValueKey('library-active-filters')),
        findsOneWidget,
      );
      expect(find.textContaining('1 hasil'), findsOneWidget);
      viewModel.dispose();
    },
  );

  testWidgets('library opens report through the named reader route', (
    tester,
  ) async {
    final observer = _RecordingNavigatorObserver();
    final viewModel = LibraryViewModel(
      repository: FakeLibraryRepository(cachedReports: reports),
    );
    await tester.pumpWidget(
      MaterialApp(
        home: LibraryScreen(viewModel: viewModel),
        navigatorObservers: <NavigatorObserver>[observer],
        onGenerateRoute: (settings) => MaterialPageRoute<void>(
          settings: settings,
          builder: (_) =>
              const Scaffold(body: Text('Reader route placeholder')),
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(
      find.byKey(
        const ValueKey('library-open-aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'),
      ),
    );
    await tester.pumpAndSettle();

    expect(
      observer.lastPushedRouteName,
      AppRoutes.report('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'),
    );
    expect(find.text('Reader route placeholder'), findsOneWidget);
    viewModel.dispose();
  });

  testWidgets('library route renders through the guarded app shell', (
    tester,
  ) async {
    await tester.pumpWidget(
      const CortexResearchApp(
        session: SessionState(isActive: true),
        initialPath: AppRoutes.library,
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Pustaka Laporan'), findsOneWidget);
    expect(find.textContaining('hasil ditemukan'), findsOneWidget);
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
