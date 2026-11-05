// Memverifikasi panel ringkasan metrik dengan angka besar dan teks aksesibel.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/core/theme/app_theme.dart';
import 'package:cortex_research_client/core/ui/research_design.dart';
import 'support/theme_conformance.dart';
import 'package:cortex_research_client/features/today/dashboard_models.dart';
import 'package:cortex_research_client/features/today/daily_offers_summary_panel.dart';
import 'package:cortex_research_client/features/today/today_dashboard_panel.dart';
import 'package:cortex_research_client/features/core_workflows/core_workflow_repository.dart';

const _summary = DashboardSummary(
  total: 123456789,
  arxivToday: null,
  researchMetrics: ResearchMetrics(
    totalProcessed: 123456789,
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

/// Menjaga lima nilai asli tetap terbaca pada matriks lebar dan skala teks.
void main() {
  testWidgets(
    'research hero retains prototype background and contrast on six themes',
    (tester) async {
      final backgrounds = <Color>{};
      for (final palette in AppColorTheme.values) {
        for (final mode in AppThemeMode.values) {
          await pumpForTheme(
            tester,
            (_) => Scaffold(
              body: TodayDashboardPanel(
                result: CoreWorkflowResult.ready(_summary),
                onRefresh: () {},
                showDiscovery: false,
              ),
            ),
            colorTheme: palette,
            mode: mode,
          );
          final card = find.byType(ResearchCard).first;
          final container = tester.widget<Container>(
            find.descendant(of: card, matching: find.byType(Container)).first,
          );
          final background = (container.decoration! as BoxDecoration).color!;
          backgrounds.add(background);
          final number = tester.widget<Text>(find.text('123456789'));
          expect(
            background,
            AppThemeTokens.forTheme(palette, mode).heroBackground,
          );
          expect(number.style?.color, const Color(0xFFFFFFFF));
          expect(number.style?.fontSize, 36);
          expect(
            (number.style!.color!.computeLuminance() + .05) /
                (background.computeLuminance() + .05),
            greaterThan(4.5),
          );
          expect(find.text('Unique in\nreports'), findsOneWidget);
          expect(find.text('Unique papers in reports'), findsNothing);
        }
      }
      expect(backgrounds, hasLength(6));
    },
  );
  for (final width in [320.0, 360.0, 390.0, 412.0, 600.0]) {
    for (final scale in [1.0, 1.3, 2.0]) {
      testWidgets('summary width=$width scale=$scale', (tester) async {
        tester.view.physicalSize = Size(width, 1600);
        tester.view.devicePixelRatio = 1;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        await tester.pumpWidget(
          MaterialApp(
            home: MediaQuery(
              data: MediaQueryData(textScaler: TextScaler.linear(scale)),
              child: Scaffold(
                body: SingleChildScrollView(
                  child: TodayDashboardPanel(
                    result: CoreWorkflowResult.ready(_summary),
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
        final first = tester.getSize(find.text('Unique in\nreports').first);
        expect(first.width, greaterThan(0));
        for (final label in [
          'Unique in\nreports',
          'Rejected by you',
          'Selected by LLM',
          'Skipped by LLM',
        ]) {
          final text = tester.widget<Text>(find.text(label));
          expect(text.textAlign, TextAlign.center);
          final container = find
              .ancestor(of: find.text(label), matching: find.byType(Container))
              .first;
          final other = find
              .ancestor(
                of: find.text('Unique in\nreports'),
                matching: find.byType(Container),
              )
              .first;
          expect(
            tester.getSize(container).height,
            closeTo(tester.getSize(other).height, 1),
          );
          expect(
            tester.getSize(container).width,
            closeTo(tester.getSize(other).width, 1),
          );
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
        expect(find.text('12'), findsOneWidget);
        expect(find.text('papers offered today'), findsOneWidget);
        expect(
          find.byKey(const ValueKey('offer-preview-paper-0')),
          findsOneWidget,
        );
        expect(
          find.byKey(const ValueKey('offer-preview-paper-1')),
          findsOneWidget,
        );
        expect(
          find.byKey(const ValueKey('offer-preview-paper-2')),
          findsNothing,
        );
        expect(find.text('+ 10 more papers'), findsOneWidget);
        await tester.ensureVisible(
          find.byKey(const ValueKey('today-open-daily-offers')),
        );
        await tester.tap(find.byKey(const ValueKey('today-open-daily-offers')));
        expect(opened, 1);
        expect(tester.takeException(), isNull);
      });
    }
  }
  for (final count in [1, 2, 3, 10]) {
    testWidgets('offers preview stays bounded with $count papers', (
      tester,
    ) async {
      final papers = List<WorkflowPaper>.generate(
        count,
        (index) => WorkflowPaper(
          id: 'paper-$index',
          title: 'Research paper',
          authors: const [],
          abstractText: '',
          sourceUrl: '',
          status: 'pending_triage',
          version: 1,
          updatedAt: DateTime.utc(2026, 10, 28),
          category: index == 0
              ? 'A longer research category name'
              : 'Category $index',
        ),
      );
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SingleChildScrollView(
              child: DailyOffersSummaryPanel(
                snapshot: DailyListSnapshot(
                  localDate: '2026-10-28',
                  papers: papers,
                ),
                onOpen: () {},
              ),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      for (var index = 0; index < count; index++) {
        expect(
          find.byKey(ValueKey('offer-preview-paper-$index')),
          index < 2 ? findsOneWidget : findsNothing,
        );
      }
      expect(find.text('$count'), findsOneWidget);
      expect(
        find.text(count == 1 ? 'paper offered today' : 'papers offered today'),
        findsOneWidget,
      );
      expect(tester.takeException(), isNull);
    });
  }
}
