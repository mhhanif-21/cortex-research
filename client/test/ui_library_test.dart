// Purpose: memverifikasi shell, state konten, filter, offline, dan hapus layar pustaka.

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/features/library/library_models.dart';
import 'package:cortex_research_client/features/library/library_screen.dart';
import 'package:cortex_research_client/features/library/library_view_model.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_models.dart';
import 'support/fake_repositories.dart';
import 'support/fixtures.dart';
import 'support/theme_conformance.dart';

Widget _host(LibraryViewModel viewModel) => MaterialApp(
  builder: (context, child) => MediaQuery(
    data: MediaQuery.of(context).copyWith(disableAnimations: true),
    child: child!,
  ),
  home: LibraryScreen(viewModel: viewModel),
);

void main() {
  final reports = LibraryFixtures.reports();
  final firstId = reports.first.id;

  testWidgets('library renders on all six theme combinations', (tester) async {
    final viewModel = LibraryViewModel(
      repository: FakeLibraryRepository(cachedReports: reports),
    );
    await pumpForAllThemes(
      tester,
      (context) => LibraryScreen(viewModel: viewModel),
    );
    viewModel.dispose();
  });

  testWidgets('library renders without overflow at large text scale', (
    tester,
  ) async {
    final viewModel = LibraryViewModel(
      repository: FakeLibraryRepository(cachedReports: reports),
    );
    await pumpForAllThemes(
      tester,
      (context) => LibraryScreen(viewModel: viewModel),
      textScale: 1.3,
    );
    viewModel.dispose();
  });

  testWidgets('library shows a skeleton while the first page loads', (
    tester,
  ) async {
    final completer = Completer<LibraryPageResult>();
    final viewModel = LibraryViewModel(
      repository: FakeLibraryRepository(
        cachedReports: const <LibraryReport>[],
        pageHandler: (_, __) => completer.future,
      ),
    );
    await tester.pumpWidget(_host(viewModel));
    await tester.pump();

    expect(find.byKey(const ValueKey('library-skeleton')), findsOneWidget);

    completer.complete(LibraryPageResult.success(const <LibraryReport>[]));
    await tester.pumpAndSettle();
    viewModel.dispose();
  });

  testWidgets('library shows the empty state without any reports', (
    tester,
  ) async {
    final viewModel = LibraryViewModel(
      repository: FakeLibraryRepository(cachedReports: const <LibraryReport>[]),
    );
    await tester.pumpWidget(_host(viewModel));
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('library-empty')), findsOneWidget);
    expect(find.byKey(const ValueKey('library-no-results')), findsNothing);
    viewModel.dispose();
  });

  testWidgets('library shows no results when filters match nothing', (
    tester,
  ) async {
    final viewModel = LibraryViewModel(
      repository: FakeLibraryRepository(
        cachedReports: reports,
        pageHandler: (_, filters) async => filters.keyword.trim().isEmpty
            ? LibraryPageResult.success(reports)
            : LibraryPageResult.success(const <LibraryReport>[]),
      ),
    );
    await tester.pumpWidget(_host(viewModel));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('library-search')), 'zzz');
    await tester.pump(const Duration(milliseconds: 400));
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('library-no-results')), findsOneWidget);
    expect(find.byKey(const ValueKey('library-empty')), findsNothing);
    viewModel.dispose();
  });

  testWidgets('search is debounced before the server query is sent', (
    tester,
  ) async {
    final repository = FakeLibraryRepository(cachedReports: reports);
    final viewModel = LibraryViewModel(repository: repository);
    await tester.pumpWidget(_host(viewModel));
    await tester.pumpAndSettle();
    final initialRequests = repository.requestedFilters.length;

    await tester.enterText(find.byKey(const ValueKey('library-search')), 'ret');
    await tester.pump(const Duration(milliseconds: 200));
    expect(repository.requestedFilters.length, initialRequests);

    await tester.pump(const Duration(milliseconds: 200));
    await tester.pumpAndSettle();
    expect(repository.requestedFilters.last.keyword, 'ret');
    viewModel.dispose();
  });

  testWidgets('category and format filters update the server query', (
    tester,
  ) async {
    final repository = FakeLibraryRepository(cachedReports: reports);
    final viewModel = LibraryViewModel(repository: repository);
    await tester.pumpWidget(_host(viewModel));
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const ValueKey('library-filter-button')));
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const ValueKey('library-category-filter')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('machine-learning').last);
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const ValueKey('library-apply-filters')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('library-format-button')));
    await tester.pumpAndSettle();
    await tester.tap(
      find.byKey(const ValueKey('library-report-format-filter')),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text(proseSummaryV1).last);
    await tester.pumpAndSettle();

    final applyButton = find.byKey(const ValueKey('library-apply-filters'));
    await tester.ensureVisible(applyButton);
    await tester.pumpAndSettle();
    await tester.tap(applyButton);
    await tester.pumpAndSettle();

    expect(repository.requestedFilters.last.category, 'machine-learning');
    expect(repository.requestedFilters.last.pipelineVersion, proseSummaryV1);
    viewModel.dispose();
  });

  testWidgets('sort filter updates the server query and result order', (
    tester,
  ) async {
    final repository = FakeLibraryRepository(cachedReports: reports);
    final viewModel = LibraryViewModel(repository: repository);
    await tester.pumpWidget(_host(viewModel));
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const ValueKey('library-sort-button')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('library-sort')));
    await tester.pumpAndSettle();
    await tester.tap(find.text(LibrarySortOrder.oldest.label).last);
    await tester.pumpAndSettle();

    final applyButton = find.byKey(const ValueKey('library-apply-filters'));
    await tester.ensureVisible(applyButton);
    await tester.pumpAndSettle();
    await tester.tap(applyButton);
    await tester.pumpAndSettle();

    expect(repository.requestedFilters.last.sort, LibrarySortOrder.oldest);
    expect(viewModel.state.reports.first.id, reports.last.id);
    viewModel.dispose();
  });

  testWidgets('library shows the offline banner for offline sync state', (
    tester,
  ) async {
    final viewModel = LibraryViewModel(
      repository: FakeLibraryRepository(
        cachedReports: reports,
        pageHandler: (_, __) async =>
            LibraryPageResult.offline(reports: reports),
      ),
    );
    await tester.pumpWidget(_host(viewModel));
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('app-offline-banner')), findsOneWidget);
    viewModel.dispose();
  });

  testWidgets('library hides the offline banner when synced', (tester) async {
    final viewModel = LibraryViewModel(
      repository: FakeLibraryRepository(cachedReports: reports),
    );
    await tester.pumpWidget(_host(viewModel));
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('app-offline-banner')), findsNothing);
    viewModel.dispose();
  });

  testWidgets('delete asks for confirmation before calling the repository', (
    tester,
  ) async {
    final deleted = <String>[];
    final viewModel = LibraryViewModel(
      repository: FakeLibraryRepository(
        cachedReports: reports,
        deleteHandler: (reportId) async {
          deleted.add(reportId);
          return LibraryDeleteOutcome.deleted();
        },
      ),
    );
    await tester.pumpWidget(_host(viewModel));
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(ValueKey('library-menu-$firstId')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(ValueKey('library-delete-$firstId')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Keep'));
    await tester.pumpAndSettle();

    expect(deleted, isEmpty);

    await tester.tap(find.byKey(ValueKey('library-menu-$firstId')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(ValueKey('library-delete-$firstId')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Delete'));
    await tester.pumpAndSettle();

    expect(deleted, <String>[firstId]);
    expect(find.byKey(ValueKey('library-card-$firstId')), findsNothing);
    viewModel.dispose();
  });
}
