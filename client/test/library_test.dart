// Purpose: verify server-driven filtering, cursor pagination, rating, and routing.

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/core/api/core_api_client.dart';
import 'package:cortex_research_client/core/navigation/app_routes.dart';
import 'package:cortex_research_client/core/widgets/primary_navigation_shell.dart';
import 'package:cortex_research_client/features/library/core_library_repository.dart';
import 'package:cortex_research_client/features/library/library_models.dart';
import 'support/fake_repositories.dart';
import 'support/fixtures.dart';
import 'package:cortex_research_client/features/library/library_screen.dart';
import 'package:cortex_research_client/features/library/library_view_model.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_api.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_models.dart';

void main() {
  final reports = LibraryFixtures.reports();

  test('sort changes clear old cursor and preserve server ordering', () async {
    final pending = Completer<LibraryPageResult>();
    final serverOrder = reports.reversed.toList(growable: false);
    final repository = FakeLibraryRepository(
      cachedReports: reports,
      pageHandler: (_, filters) async => filters.sort == LibrarySortOrder.newest
          ? LibraryPageResult.success(
              reports.take(1).toList(),
              nextCursor: 'old-cursor',
            )
          : pending.future,
    );
    final viewModel = LibraryViewModel(repository: repository);
    await viewModel.load();
    final changing = viewModel.setFilters(
      const LibraryFilters(sort: LibrarySortOrder.highestRated),
    );
    expect(viewModel.state.nextCursor, isNull);
    await viewModel.loadMore();
    expect(repository.requestedCursors, <String?>[null, null]);
    pending.complete(LibraryPageResult.success(serverOrder));
    await changing;
    expect(
      viewModel.state.reports.map((report) => report.id),
      serverOrder.map((report) => report.id),
    );
    viewModel.dispose();
  });

  test(
    'library filters and cursor are forwarded to the Core report API',
    () async {
      final client = _StubCoreClient(<ApiResult<Object?>>[
        ApiResult<Object?>.success(<String, Object?>{
          'items': <Object?>[],
          'next_cursor': 'cursor-2',
        }),
        ApiResult<Object?>.success(<String, Object?>{
          'items': <Object?>[],
          'next_cursor': null,
        }),
      ]);
      final repository = CoreLibraryRepository(
        api: CoreReportPipelineApi(client: client),
        metadataFactory: ({String? idempotencyKey}) =>
            const ApiRequestMetadata(correlationId: 'corr-library'),
      );
      final filters = LibraryFilters(
        keyword: 'retrieval',
        category: 'machine-learning',
        pipelineVersion: proseSummaryV1,
        sort: LibrarySortOrder.highestRated,
      );

      final first = await repository.fetchPage(filters: filters);
      expect(first.nextCursor, 'cursor-2');
      await repository.fetchPage(cursor: first.nextCursor, filters: filters);

      final firstPath = client.paths.first;
      expect(firstPath, contains('page_size=25'));
      expect(firstPath, contains('sort=highest_rated'));
      expect(firstPath, contains('group_by_paper=true'));
      expect(firstPath, contains('keyword=retrieval'));
      expect(firstPath, contains('category=machine-learning'));
      expect(firstPath, contains('pipeline_version=$proseSummaryV1'));
      expect(client.paths.last, contains('cursor=cursor-2'));
    },
  );

  test('filters are applied on the server across loaded pages', () async {
    final repository = FakeLibraryRepository(cachedReports: reports);
    final viewModel = LibraryViewModel(repository: repository);
    await viewModel.load();

    await viewModel.setFilters(
      const LibraryFilters(category: 'machine-learning'),
    );

    expect(viewModel.state.reports, hasLength(2));
    expect(repository.requestedFilters.last.category, 'machine-learning');
    expect(viewModel.state.filters.isActive, isTrue);
    viewModel.dispose();
  });

  test(
    'category and format facets include options beyond loaded reports',
    () async {
      final repository = FakeLibraryRepository(
        cachedReports: reports.take(1).toList(growable: false),
        facets: const LibraryFacets(
          categories: <String>['cs.ai', 'cs.cv', 'cs.lg'],
          formats: <LibraryFormatOption>[
            LibraryFormatOption(
              pipelineVersion: proseSummaryV1,
              label: 'Prose Summary',
            ),
            LibraryFormatOption(
              pipelineVersion: aspectMatrixV1,
              label: 'Aspect Matrix',
            ),
          ],
        ),
      );
      final viewModel = LibraryViewModel(repository: repository);
      await viewModel.load();

      expect(viewModel.categories, <String>['cs.ai', 'cs.cv', 'cs.lg']);
      expect(
        viewModel.formats.map((option) => option.pipelineVersion),
        <String>[proseSummaryV1, aspectMatrixV1],
      );
      viewModel.dispose();
    },
  );

  test('clear all filters restores the unfiltered list', () async {
    final viewModel = LibraryViewModel(
      repository: FakeLibraryRepository(cachedReports: reports),
    );
    await viewModel.load();
    await viewModel.setFilters(
      const LibraryFilters(category: 'machine-learning'),
    );
    expect(viewModel.state.reports, hasLength(2));

    await viewModel.clearFilters();

    expect(viewModel.state.reports, hasLength(3));
    expect(viewModel.state.filters.isActive, isFalse);
    viewModel.dispose();
  });

  test('category and report format combine and clear across pages', () async {
    final viewModel = LibraryViewModel(
      repository: FakeLibraryRepository(cachedReports: reports),
    );
    await viewModel.load();
    await viewModel.setFilters(
      const LibraryFilters(
        category: 'machine-learning',
        pipelineVersion: proseSummaryV1,
      ),
    );

    expect(viewModel.state.reports, hasLength(2));
    expect(viewModel.state.filters.activeLabels, hasLength(2));
    await viewModel.clearFilters();
    expect(viewModel.state.reports, hasLength(3));
    expect(viewModel.state.filters.isActive, isFalse);
    viewModel.dispose();
  });

  test('cached library is visible before refresh completes', () async {
    final completer = Completer<LibraryPageResult>();
    final viewModel = LibraryViewModel(
      repository: FakeLibraryRepository(
        cachedReports: reports,
        pageHandler: (_, __) => completer.future,
      ),
    );

    final loadFuture = viewModel.load();
    await Future<void>.delayed(Duration.zero);

    expect(viewModel.state.reports, hasLength(3));
    expect(viewModel.state.syncState, LibrarySyncState.stale);

    completer.complete(LibraryPageResult.success(reports));
    await loadFuture;
    expect(viewModel.state.syncState, LibrarySyncState.synced);
    viewModel.dispose();
  });

  test('cached library remains visible after refresh failure', () async {
    final viewModel = LibraryViewModel(
      repository: FakeLibraryRepository(
        cachedReports: reports,
        pageHandler: (_, __) async =>
            LibraryPageResult.failure('Refresh gagal; cache lokal dipakai.'),
      ),
    );

    await viewModel.load();

    expect(viewModel.state.reports, hasLength(3));
    expect(viewModel.state.syncState, LibrarySyncState.failure);
    expect(viewModel.state.message, 'Refresh gagal; cache lokal dipakai.');
    viewModel.dispose();
  });

  test('load more appends the next page without duplicates', () async {
    final firstPage = reports.take(2).toList(growable: false);
    final secondPage = reports.skip(2).toList(growable: false);
    final repository = FakeLibraryRepository(
      cachedReports: reports,
      pageHandler: (cursor, filters) async {
        if (cursor == null) {
          return LibraryPageResult.success(firstPage, nextCursor: 'page-2');
        }
        return LibraryPageResult.success(secondPage);
      },
    );
    final viewModel = LibraryViewModel(repository: repository);
    await viewModel.load();
    expect(viewModel.state.reports, hasLength(2));
    expect(viewModel.state.hasMore, isTrue);

    await viewModel.loadMore();

    expect(repository.requestedCursors, <String?>[null, 'page-2']);
    expect(viewModel.state.reports.map((report) => report.id), <String>[
      firstPage[0].id,
      firstPage[1].id,
      secondPage[0].id,
    ]);
    expect(viewModel.state.hasMore, isFalse);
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
    expect(viewModel.state.message, contains('between 1 and 10'));

    await viewModel.rateReport(reports.first.id, 8);
    expect(ratedIds, <String>['${reports.first.id}:8']);
    expect(viewModel.state.reports.first.rating, 8);

    await viewModel.rateReport(reports[1].id, 6);
    expect(viewModel.state.message, contains('conflicts with a newer change'));
    viewModel.dispose();
  });

  testWidgets(
    'library renders active filters and offline recovery without status clutter',
    (tester) async {
      final viewModel = LibraryViewModel(
        repository: FakeLibraryRepository(
          cachedReports: reports,
          pageHandler: (_, filters) async {
            if (filters.keyword.trim().isEmpty) {
              return LibraryPageResult.offline(reports: reports);
            }
            return LibraryPageResult.success(
              reports
                  .where(
                    (report) =>
                        report.title.toLowerCase().contains(
                          filters.keyword.trim().toLowerCase(),
                        ) ||
                        report.summary.toLowerCase().contains(
                          filters.keyword.trim().toLowerCase(),
                        ),
                  )
                  .toList(growable: false),
            );
          },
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
      expect(
        find.text('No connection. Showing saved reports.'),
        findsOneWidget,
      );

      await tester.tap(find.byKey(const ValueKey('library-filter-button')));
      await tester.pumpAndSettle();
      expect(find.text('All categories'), findsOneWidget);
      expect(find.text('Report format'), findsNothing);
      expect(find.text('Relevance tag'), findsNothing);
      expect(find.text('Contribution type'), findsNothing);
      expect(find.text('Minimum rating'), findsNothing);
      final applyButton = find.byKey(const ValueKey('library-apply-filters'));
      await tester.ensureVisible(applyButton);
      await tester.pumpAndSettle();
      await tester.tap(applyButton);
      await tester.pumpAndSettle();

      await tester.enterText(
        find.byKey(const ValueKey('library-search')),
        'retrieval',
      );
      await tester.pump(const Duration(milliseconds: 400));
      await tester.pumpAndSettle();
      expect(
        find.byKey(const ValueKey('library-active-filters')),
        findsOneWidget,
      );
      expect(viewModel.state.reports, hasLength(1));
      expect(find.byKey(const ValueKey('library-status')), findsNothing);
      viewModel.dispose();
    },
  );

  testWidgets('library load more reveals the second page', (tester) async {
    final firstPage = reports.take(2).toList(growable: false);
    final secondPage = reports.skip(2).toList(growable: false);
    final viewModel = LibraryViewModel(
      repository: FakeLibraryRepository(
        cachedReports: reports,
        pageHandler: (cursor, filters) async {
          if (cursor == null) {
            return LibraryPageResult.success(firstPage, nextCursor: 'page-2');
          }
          return LibraryPageResult.success(secondPage);
        },
      ),
    );
    await tester.pumpWidget(
      MaterialApp(home: LibraryScreen(viewModel: viewModel)),
    );
    await tester.pumpAndSettle();

    expect(
      find.byKey(ValueKey('library-card-${secondPage.first.id}')),
      findsNothing,
    );
    expect(find.textContaining('another page is available'), findsNothing);
    expect(find.byKey(const ValueKey('library-status')), findsNothing);
    final loadMore = find.byKey(const ValueKey('library-load-more'));
    await tester.ensureVisible(loadMore);
    await tester.pumpAndSettle();
    await tester.tap(loadMore);
    await tester.pumpAndSettle();

    expect(
      find.byKey(ValueKey('library-card-${secondPage.first.id}')),
      findsOneWidget,
    );
    expect(find.byKey(const ValueKey('library-load-more')), findsNothing);
    viewModel.dispose();
  });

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

  testWidgets('library screen renders through the primary shell', (
    tester,
  ) async {
    final viewModel = LibraryViewModel(
      repository: FakeLibraryRepository(cachedReports: reports),
    );
    await tester.pumpWidget(
      MaterialApp(
        home: PrimaryNavigationShell(
          currentPath: AppRoutes.library,
          onNotificationsRequested: () {},
          tabs: <Widget>[
            const SizedBox.shrink(),
            const SizedBox.shrink(),
            LibraryScreen(viewModel: viewModel),
            const SizedBox.shrink(),
          ],
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Library'), findsOneWidget);
    expect(find.text('Cortex Research'), findsOneWidget);
    expect(find.textContaining('results found'), findsNothing);
    viewModel.dispose();
  });
}

class _StubCoreClient implements CoreApiClient {
  _StubCoreClient(this.results);

  final List<ApiResult<Object?>> results;
  final List<String> paths = <String>[];

  @override
  Future<ApiResult<T>> fetch<T>(ApiQuery<T> query) async {
    paths.add(query.path);
    return results.removeAt(0) as ApiResult<T>;
  }

  @override
  Future<ApiResult<T>> send<T>(ApiCommand<T> command) async {
    paths.add(command.path);
    return results.removeAt(0) as ApiResult<T>;
  }
}

class _RecordingNavigatorObserver extends NavigatorObserver {
  String? lastPushedRouteName;

  @override
  void didPush(Route<dynamic> route, Route<dynamic>? previousRoute) {
    lastPushedRouteName = route.settings.name;
    super.didPush(route, previousRoute);
  }
}
