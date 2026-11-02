// Memverifikasi pemisahan domain global dan breakdown pilihan aktif akun.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/features/today/dashboard_models.dart';
import 'package:cortex_research_client/features/today/arxiv_daily_summary_panel.dart';

/// Menjaga nol terverifikasi, status sumber dan total union tetap jelas.
void main() {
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
      expect(find.text('No new papers in Computer Science.'), findsOneWidget);
      expect(find.textContaining('Data status:'), findsNothing);
      expect(find.textContaining('America/'), findsNothing);

      await tester.ensureVisible(find.text('My topics'));
      await tester.tap(find.text('My topics'));
      await tester.pumpAndSettle();
      expect(find.text('3 new papers'), findsOneWidget);
      expect(find.text('5 new papers'), findsNothing);
      expect(find.text('Statistics'), findsNothing);
      expect(find.text('Artificial Intelligence'), findsOneWidget);
      expect(find.text('No new papers in Econometrics.'), findsOneWidget);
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
