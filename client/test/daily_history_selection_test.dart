// Memverifikasi riwayat menyediakan pemilihan selama server masih mengizinkannya.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/features/today/daily_list_history_screen.dart';
import 'package:cortex_research_client/features/today/today_models.dart';
import 'support/fake_repositories.dart';

/// Menguji deadline riwayat dengan repositori boundary dan renderer production.
void main() {
  for (final expired in [false, true]) {
    testWidgets(
      'history selection is available until deadline expired=$expired',
      (tester) async {
        final now = DateTime.now().toUtc();
        final repo = FakeTodayRepository(
          refreshHandler: () async => ApiResult.success(
            TodaySnapshot(
              fetchedAtUtc: now,
              canSelect: true,
              expiresAt: now.add(Duration(hours: expired ? -1 : 1)),
              papers: const [
                DailyPaper(
                  id: 'paper',
                  title: 'Paper',
                  authors: 'Author',
                  topic: 'Topic',
                  abstractSnippet: 'Abstract',
                  category: 'cs.SE',
                  sourceUrl: 'https://arxiv.org/abs/2610.00001',
                ),
              ],
            ),
          ),
        );
        await tester.pumpWidget(
          MaterialApp(
            home: DailyListHistoryScreen(
              targetDate: '2026-10-28',
              repository: repo,
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(
          find.byKey(const ValueKey('history-select-papers')),
          expired ? findsNothing : findsOneWidget,
        );
      },
    );
  }
}
