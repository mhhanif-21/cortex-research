// Memverifikasi cakupan arXiv dan total unik tanpa menjumlahkan kategori yang tumpang tindih.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/features/today/arxiv_daily_summary_panel.dart';
import 'package:cortex_research_client/features/today/dashboard_models.dart';
import 'support/theme_conformance.dart';

/// Menjaga pilihan cakupan dan perluasan rincian menggunakan snapshot nyata pada boundary.
void main() {
  testWidgets(
    'All and My topics retain scoped totals and expand category rows on six themes',
    (tester) async {
      final global = ArxivGlobalSummary(
        totalUnique: 99,
        categories: [
          for (var index = 0; index < 8; index++)
            ArxivMainCategoryCount(
              key: 'group-$index',
              name: 'Group $index',
              count: 20 - index,
            ),
        ],
        announcementDate: '2026-10-31',
        updatedAt: DateTime.utc(2026, 10, 31),
        dataStatus: 'fresh',
        sourceTimezone: 'America/New_York',
      );
      final active = ArxivDailyCount.fromJson({
        'count': 7,
        'announcement_date': '2026-10-31',
        'local_date': '2026-10-31',
        'updated_at': '2026-10-31T00:00:00Z',
        'data_status': 'fresh',
        'timezone': 'Asia/Jakarta',
        'active': true,
        'categories': [
          {
            'category_code': 'cs.SE',
            'name': 'Software Engineering',
            'count': 7,
          },
        ],
      });
      await pumpForAllThemes(
        tester,
        (_) => Scaffold(
          body: SingleChildScrollView(
            child: ArxivDailySummaryPanel(global: global, active: active),
          ),
        ),
      );
      expect(find.text('99 new papers'), findsOneWidget);
      expect(find.text('Group 3'), findsNothing);
      await tester.tap(find.byKey(const ValueKey('arxiv-expand-counts')));
      await tester.pumpAndSettle();
      expect(find.text('Group 7'), findsOneWidget);
      await tester.tap(find.text('My topics'));
      await tester.pumpAndSettle();
      expect(find.text('7 new papers'), findsOneWidget);
      expect(find.text('Software Engineering'), findsOneWidget);
      expect(find.text('99 new papers'), findsNothing);
      expect(tester.takeException(), isNull);
    },
  );
}
