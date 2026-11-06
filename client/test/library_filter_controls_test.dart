// Memverifikasi tiga kontrol filter horizontal dan pengiriman pilihan ke repositori.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/features/library/library_models.dart';
import 'package:cortex_research_client/features/library/library_screen.dart';
import 'package:cortex_research_client/features/library/library_view_model.dart';
import 'support/fake_repositories.dart';
import 'support/fixtures.dart';

/// Memeriksa pilihan filter dengan view model production dan batas jaringan terisolasi.
void main() {
  testWidgets(
    'three controls are horizontal and apply category and sort independently',
    (tester) async {
      final calls = <LibraryFilters>[];
      final reports = LibraryFixtures.reports();
      final vm = LibraryViewModel(
        repository: FakeLibraryRepository(
          cachedReports: reports,
          facets: const LibraryFacets(
            categories: [
              'Computer Science',
              'Economics',
              'Electrical Engineering and Systems Science',
              'Mathematics',
              'Physics',
              'Quantitative Biology',
              'Quantitative Finance',
              'Statistics',
            ],
            formats: [],
          ),
          pageHandler: (_, filters) async {
            calls.add(filters);
            return LibraryPageResult.success(reports);
          },
        ),
      );
      addTearDown(vm.dispose);
      await tester.pumpWidget(MaterialApp(home: LibraryScreen(viewModel: vm)));
      await tester.pumpAndSettle();
      final category = find.byKey(const ValueKey('library-filter-button'));
      final format = find.byKey(const ValueKey('library-format-button'));
      final sort = find.byKey(const ValueKey('library-sort-button'));
      expect(tester.getTopLeft(category).dy, tester.getTopLeft(format).dy);
      expect(tester.getTopLeft(sort).dy, tester.getTopLeft(format).dy);
      expect(
        tester.getTopLeft(format).dx - tester.getTopRight(category).dx,
        16,
      );
      expect(tester.getTopLeft(sort).dx - tester.getTopRight(format).dx, 16);
      final bounds = tester
          .getRect(category)
          .expandToInclude(tester.getRect(sort));
      expect(
        bounds.center.dx,
        closeTo(tester.getSize(find.byType(Scaffold).first).width / 2, 1),
      );
      await tester.tap(category);
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('library-sort')), findsNothing);
      expect(find.byType(ListTile), findsNWidgets(9));
      await tester.tap(find.text('Computer Science').last);
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('library-apply-filters')));
      await tester.pumpAndSettle();
      expect(calls.last.category, 'Computer Science');
      await tester.ensureVisible(sort);
      await tester.tap(sort);
      await tester.pumpAndSettle();
      await tester.tap(find.text('Oldest first').last);
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('library-apply-filters')));
      await tester.pumpAndSettle();
      expect(calls.last.sort, LibrarySortOrder.oldest);
      expect(calls.last.category, 'Computer Science');
      await tester.ensureVisible(category);
      await tester.tap(category);
      await tester.pumpAndSettle();
      await tester.tap(find.text('All categories'));
      await tester.tap(find.text('Cancel'));
      await tester.pumpAndSettle();
      expect(calls.last.category, 'Computer Science');
      expect(tester.takeException(), isNull);
    },
  );
}
