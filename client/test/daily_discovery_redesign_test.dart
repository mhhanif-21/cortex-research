// Memverifikasi kartu riwayat editorial tetap mengungkap abstrak dan status asli.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/features/today/daily_list_history_screen.dart';
import 'package:cortex_research_client/features/today/today_models.dart';
import 'support/fake_repositories.dart';
import 'support/theme_conformance.dart';

/// Memastikan tema dan perluasan tidak mengubah keputusan paper.
void main() {
  testWidgets(
    'daily discovery shows real decision and expands abstract on six themes',
    (tester) async {
      final repository = FakeTodayRepository(
        refreshHandler: () async => ApiResult.success(
          TodaySnapshot(
            fetchedAtUtc: DateTime.utc(2026, 10, 31),
            papers: const [
              DailyPaper(
                id: 'history',
                title: 'A long research title for discovery',
                authors: 'Research team',
                topic: 'Software Engineering',
                abstractSnippet:
                    'First sentence. Second sentence. Third sentence.',
                category: 'cs.SE',
                sourceUrl: 'https://arxiv.org/abs/2610.00001',
                status: PaperStatus.rejected,
              ),
            ],
          ),
        ),
      );
      for (final width in [320.0, 600.0]) {
        await pumpForAllThemes(
          tester,
          (_) => DailyListHistoryScreen(
            targetDate: '2026-10-31',
            repository: repository,
          ),
          size: Size(width, 844),
          textScale: 1.3,
        );
      }
      expect(find.text('Rejected'), findsOneWidget);
      final paperTitle = tester.widget<Text>(
        find.text('A long research title for discovery'),
      );
      expect(paperTitle.style?.fontSize, 21);
      expect(paperTitle.style?.height, 1.22);
      final heading = tester.widget<Text>(find.text('Daily Discovery'));
      expect(heading.style?.fontSize, 30);
      expect(heading.style?.height, 1.05);
      expect(find.text('PAPER SELECTION SUMMARY'), findsOneWidget);
      final more = find.text('Show more');
      await tester.ensureVisible(more);
      await tester.tap(more);
      await tester.pumpAndSettle();
      expect(find.text('Show less'), findsOneWidget);
      expect(
        tester
            .widget<Text>(
              find.text('First sentence. Second sentence. Third sentence.'),
            )
            .maxLines,
        100,
      );
      expect(tester.takeException(), isNull);
    },
  );
}
