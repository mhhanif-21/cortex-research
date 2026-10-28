// Memverifikasi panel ringkasan metrik dengan angka besar dan teks aksesibel.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/features/today/dashboard_models.dart';
import 'package:cortex_research_client/features/today/daily_offers_summary_panel.dart';
import 'package:cortex_research_client/features/today/today_dashboard_panel.dart';
import 'package:cortex_research_client/features/core_workflows/core_workflow_repository.dart';

/// Menjaga lima nilai asli tetap terbaca pada matriks lebar dan skala teks.
void main() {
  for (final width in [320.0, 360.0, 390.0, 412.0, 600.0]) {
    for (final scale in [1.0, 1.3, 2.0]) {
      testWidgets('summary width=$width scale=$scale', (tester) async {
        tester.view.physicalSize = Size(width, 1600);
        tester.view.devicePixelRatio = 1;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        const summary = DashboardSummary(
          total: 123456789,
          arxivToday: null,
          researchMetrics: ResearchMetrics(
            reportsGenerated: 12345,
            rejectedByUser: 23456,
            selectedByLlm: 34567,
            skippedByLlm: 45678,
          ),
          statusCounts: DashboardStatusCounts(
            discovered: 0,
            offered: 0,
            pendingTriage: 0,
            accepted: 0,
            rejected: 0,
            failed: 0,
            deferred: 0,
            processing: 0,
          ),
        );
        await tester.pumpWidget(
          MaterialApp(
            home: MediaQuery(
              data: MediaQueryData(textScaler: TextScaler.linear(scale)),
              child: Scaffold(
                body: SingleChildScrollView(
                  child: TodayDashboardPanel(
                    result: CoreWorkflowResult.ready(summary),
                    onRefresh: () {},
                  ),
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();
        for (final value in ['123456789', '12345', '23456', '34567', '45678']) {
          expect(find.text(value), findsOneWidget);
        }
        expect(tester.takeException(), isNull);
        var opened = 0;
        final papers = List<WorkflowPaper>.generate(
          12,
          (index) => WorkflowPaper(
            id: 'paper-$index',
            title: 'Research paper',
            authors: const [],
            abstractText: '',
            sourceUrl: '',
            status: 'pending_triage',
            version: 1,
            updatedAt: DateTime.utc(2026, 10, 28),
            category: 'A very long interdisciplinary research category',
          ),
        );
        await tester.pumpWidget(
          MaterialApp(
            home: MediaQuery(
              data: MediaQueryData(textScaler: TextScaler.linear(scale)),
              child: Scaffold(
                body: SingleChildScrollView(
                  child: DailyOffersSummaryPanel(
                    snapshot: DailyListSnapshot(
                      localDate: '2026-10-28',
                      papers: papers,
                    ),
                    onOpen: () => opened++,
                  ),
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('12 papers'), findsOneWidget);
        expect(
          find.text('Category breakdown for the first 10 papers'),
          findsOneWidget,
        );
        expect(
          find.text('A very long interdisciplinary research category: 10'),
          findsOneWidget,
        );
        await tester.tap(find.byKey(const ValueKey('today-open-daily-offers')));
        expect(opened, 1);
        expect(tester.takeException(), isNull);
      });
    }
  }
}
