// Memverifikasi pemisahan domain global dan breakdown pilihan aktif akun.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/features/today/dashboard_models.dart';
import 'package:cortex_research_client/features/today/arxiv_daily_summary_panel.dart';
import 'package:cortex_research_client/features/today/arxiv_snapshot_consistency.dart';

/// Membentuk batch terukur untuk menguji batas relasi induk dan subkategori.
ArxivGlobalSummary _global(
  String key,
  int count, {
  String date = '2026-11-04',
}) => ArxivGlobalSummary(
  totalUnique: 10,
  categories: [ArxivMainCategoryCount(key: key, name: key, count: count)],
  announcementDate: date,
  updatedAt: DateTime.utc(2026, 11, 4),
  dataStatus: 'stale',
  sourceTimezone: 'America/New_York',
);

/// Membentuk rincian pilihan dari satu batch sumber dengan hitungan eksplisit.
ArxivDailyCount _active(String code, {int count = 2}) => ArxivDailyCount(
  localDate: '2026-11-04',
  count: count,
  updatedAt: DateTime.utc(2026, 11, 4),
  timezone: 'Asia/Jakarta',
  active: true,
  announcementDate: '2026-11-04',
  dataStatus: 'fresh',
  categories: [ArxivCategoryCount(categoryCode: code, count: count)],
);

/// Menjaga nol terverifikasi, status sumber dan total union tetap jelas.
void main() {
  test('global counts respect every main category and announcement batch', () {
    const cases = {
      'cs.AI': 'computer-science',
      'econ.EM': 'economics',
      'eess.AS': 'electrical-engineering-and-systems-science',
      'math.AG': 'mathematics',
      'quant-ph': 'physics',
      'q-bio.NC': 'quantitative-biology',
      'q-fin.EC': 'quantitative-finance',
      'stat.ML': 'statistics',
    };
    for (final entry in cases.entries) {
      expect(
        globalSnapshotMatchesActive(
          _global(entry.value, 0),
          _active(entry.key),
        ),
        isFalse,
      );
      expect(
        globalSnapshotMatchesActive(
          _global(entry.value, 2),
          _active(entry.key),
        ),
        isTrue,
      );
      expect(
        globalSnapshotMatchesActive(
          _global(entry.value, 9, date: '2026-11-03'),
          _active(entry.key),
        ),
        isFalse,
      );
    }
  });
  testWidgets('inconsistent global snapshot never claims no new papers', (
    tester,
  ) async {
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: ArxivDailySummaryPanel(
              global: _global('computer-science', 0),
              active: _active('cs.AI', count: 1),
            ),
          ),
        ),
      ),
    );
    expect(
      find.text(
        'Counts for all categories are not ready yet. Check My topics for your selected subcategories.',
      ),
      findsOneWidget,
    );
    expect(find.textContaining('No papers in'), findsNothing);
    await tester.tap(find.text('My topics'));
    await tester.pumpAndSettle();
    expect(find.text('1 new paper'), findsOneWidget);
  });
  for (final scale in [1.0, 1.3, 2.0]) {
    testWidgets('global and active snapshots stay separate at scale $scale', (
      tester,
    ) async {
      await tester.binding.setSurfaceSize(const Size(320, 900));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      await tester.pumpWidget(
        MaterialApp(
          home: MediaQuery(
            data: MediaQueryData(textScaler: TextScaler.linear(scale)),
            child: Scaffold(
              body: SingleChildScrollView(
                child: ArxivDailySummaryPanel(
                  global: ArxivGlobalSummary(
                    totalUnique: 5,
                    announcementDate: '2026-10-28',
                    updatedAt: DateTime.utc(2026, 10, 28),
                    dataStatus: 'stale',
                    sourceTimezone: 'America/New_York',
                    categories: List.generate(
                      8,
                      (index) => ArxivMainCategoryCount(
                        key: 'group-$index',
                        name: const [
                          'Computer Science',
                          'Economics',
                          'Electrical Engineering and Systems Science',
                          'Mathematics',
                          'Physics',
                          'Quantitative Biology',
                          'Quantitative Finance',
                          'Statistics',
                        ][index],
                        count: index,
                      ),
                    ),
                  ),
                  active: ArxivDailyCount(
                    localDate: '2026-10-28',
                    count: 3,
                    updatedAt: DateTime.utc(2026, 10, 28),
                    timezone: 'Asia/Jakarta',
                    active: true,
                    announcementDate: '2026-10-28',
                    dataStatus: 'fresh',
                    categories: const [
                      ArxivCategoryCount(
                        categoryCode: 'cs.AI',
                        name: 'Artificial Intelligence',
                        count: 3,
                      ),
                      ArxivCategoryCount(
                        categoryCode: 'econ.EM',
                        name: 'Econometrics',
                        count: 0,
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('5 new papers'), findsOneWidget);
      expect(find.text('3 new papers'), findsNothing);
      expect(find.text('Statistics'), findsOneWidget);
      expect(find.text('Artificial Intelligence'), findsNothing);
      expect(find.textContaining('Computer Science'), findsNothing);
      await tester.ensureVisible(
        find.byKey(const ValueKey('arxiv-expand-counts')),
      );
      await tester.tap(find.byKey(const ValueKey('arxiv-expand-counts')));
      await tester.pumpAndSettle();
      expect(
        find.text('Electrical Engineering and Systems Science'),
        findsOneWidget,
      );
      expect(
        find.text('No papers in Computer Science on 2026-10-28.'),
        findsOneWidget,
      );
      expect(find.textContaining('Data status:'), findsNothing);
      expect(find.textContaining('America/'), findsNothing);

      await tester.ensureVisible(find.text('My topics'));
      await tester.tap(find.text('My topics'));
      await tester.pumpAndSettle();
      expect(find.text('3 new papers'), findsOneWidget);
      expect(find.text('5 new papers'), findsNothing);
      expect(find.text('Statistics'), findsNothing);
      expect(find.text('Artificial Intelligence'), findsOneWidget);
      expect(
        find.text('No papers in Econometrics on 2026-10-28.'),
        findsOneWidget,
      );
      expect(find.text('IN YOUR SELECTED SUBCATEGORIES'), findsOneWidget);
      expect(find.byKey(const ValueKey('arxiv-active-total')), findsOneWidget);
      expect(find.byKey(const ValueKey('arxiv-global-total')), findsNothing);

      await tester.tap(find.text('All'));
      await tester.pumpAndSettle();
      expect(find.text('5 new papers'), findsOneWidget);
      expect(find.text('3 new papers'), findsNothing);
      expect(
        find.text('Electrical Engineering and Systems Science'),
        findsNothing,
      );
      expect(find.text('Show all 7'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  }
  testWidgets('missing snapshots are unavailable rather than synthetic zero', (
    tester,
  ) async {
    await tester.pumpWidget(
      const MaterialApp(
        home: Scaffold(
          body: ArxivDailySummaryPanel(global: null, active: null),
        ),
      ),
    );
    expect(
      find.text('New paper counts are not available yet.'),
      findsOneWidget,
    );
    expect(find.text('0 new papers'), findsNothing);
    await tester.tap(find.text('My topics'));
    await tester.pumpAndSettle();
    expect(find.text('New paper counts are not available yet.'), findsNothing);
    expect(
      find.text('Paper counts for your selections are not available yet.'),
      findsOneWidget,
    );
    expect(find.text('0 new papers'), findsNothing);
    expect(tester.takeException(), isNull);
  });
}
