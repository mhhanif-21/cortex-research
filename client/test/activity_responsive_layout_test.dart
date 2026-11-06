// Memverifikasi geometri tombol dan label Activity pada layar serta teks berbeda.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/features/pending/pending_screen.dart';
import 'package:cortex_research_client/features/pending/pending_view_model.dart';
import 'support/fake_repositories.dart';
import 'support/fixtures.dart';
import 'package:cortex_research_client/features/pending/pending_models.dart';

/// Memeriksa tampilan production tanpa memanggil jaringan eksternal.
void main() {
  testWidgets('status dots follow nonempty lists and clear after refresh', (
    tester,
  ) async {
    final model = PendingViewModel(
      repository: FakePendingRepository(papers: []),
    );
    addTearDown(model.dispose);
    await tester.pumpWidget(MaterialApp(home: PendingScreen(viewModel: model)));
    await tester.pumpAndSettle();
    final item = PendingFixtures.papers().first;
    model.state = model.state.copyWith(
      deferredPapers: [item],
      processingPapers: [item],
      failedPapers: [item],
    );
    model.setTab(PendingTab.processing);
    await tester.pumpAndSettle();
    for (final status in ['deferred', 'processing', 'failed']) {
      final dot = find.byKey(ValueKey('activity-status-dot-$status'));
      expect(dot, findsOneWidget);
      final widget = tester.widget<Container>(dot);
      expect(
        (widget.decoration! as BoxDecoration).color,
        Theme.of(tester.element(dot)).colorScheme.error,
      );
    }
    await model.refresh();
    await tester.pumpAndSettle();
    for (final status in ['deferred', 'processing', 'failed']) {
      expect(find.byKey(ValueKey('activity-status-dot-$status')), findsNothing);
    }
  });

  for (final width in [320.0, 360.0, 390.0, 412.0, 600.0]) {
    for (final scale in [1.0, 1.3, 2.0]) {
      testWidgets('Activity width=$width text=$scale', (tester) async {
        tester.view.physicalSize = Size(width, 1400);
        tester.view.devicePixelRatio = 1;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        final model = PendingViewModel(
          repository: FakePendingRepository(papers: []),
        );
        await tester.pumpWidget(
          MaterialApp(
            home: MediaQuery(
              data: MediaQueryData(textScaler: TextScaler.linear(scale)),
              child: PendingScreen(viewModel: model),
            ),
          ),
        );
        await tester.pumpAndSettle();
        final item = PendingFixtures.papers().first;
        model.state = model.state.copyWith(
          deferredPapers: List<PendingPaper>.filled(99, item),
          failedPapers: List<PendingPaper>.filled(1000, item),
          currentTab: PendingTab.deferred,
        );
        model.setTab(PendingTab.processing);
        await tester.pumpAndSettle();
        expect(
          find.byKey(const ValueKey('activity-status-dot-deferred')),
          findsOneWidget,
        );
        expect(
          find.byKey(const ValueKey('activity-status-dot-failed')),
          findsOneWidget,
        );
        expect(
          find.byKey(const ValueKey('activity-status-dot-processing')),
          findsNothing,
        );
        expect(find.text('99'), findsNothing);
        expect(find.text('1000'), findsNothing);
        for (final label in ['Deferred', 'Processing', 'Failed']) {
          expect(find.text(label), findsOneWidget);
        }
        expect(
          find.byKey(const ValueKey('activity-custom-research')),
          findsNothing,
        );
        expect(
          find.byKey(const ValueKey('activity-manual-arxiv')),
          findsNothing,
        );
        expect(find.text('Start a research task'), findsNothing);
        expect(
          tester
              .getTopLeft(find.byKey(const ValueKey('activity-tab-deferred')))
              .dy,
          closeTo(
            tester
                .getTopLeft(
                  find.byKey(const ValueKey('activity-tab-processing')),
                )
                .dy,
            1,
          ),
        );
        expect(tester.takeException(), isNull);
        await tester.pumpWidget(const SizedBox.shrink());
        model.dispose();
      });
    }
  }
}
