// Purpose: verify S6-T04 local triage, score, offline, and undo behavior.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/features/today/today_models.dart';
import 'package:cortex_research_client/features/triage/triage_models.dart';
import 'package:cortex_research_client/features/triage/triage_screen.dart';
import 'package:cortex_research_client/features/triage/triage_view_model.dart';

void main() {
  final paper = TodayFixtures.papers().first;

  TriageViewModel createViewModel({
    DailyPaper? triagePaper,
    bool trainingHelpEnabled = true,
    bool isOffline = false,
    TriagePolicy policy = const TriagePolicy(
      undoWindow: Duration(milliseconds: 20),
    ),
    FakeTriageOutbox? outbox,
  }) {
    return TriageViewModel(
      paper: triagePaper ?? paper,
      outbox: outbox ?? FakeTriageOutbox(),
      trainingHelpEnabled: trainingHelpEnabled,
      isOffline: isOffline,
      policy: policy,
      mutationIdFactory: () => 'mutation-001',
    );
  }

  test('reject undo cancels staged mutation before expiry', () async {
    final outbox = FakeTriageOutbox();
    final viewModel = createViewModel(outbox: outbox);

    await viewModel.submit(TriageAction.reject, scoreText: '7');
    expect(outbox.stagedMutations, hasLength(1));
    expect(outbox.pendingSyncMutations, isEmpty);

    await viewModel.undo();

    expect(outbox.pendingSyncMutations, isEmpty);
    expect(outbox.cancelledMutations, hasLength(1));
    expect(viewModel.state.paper.status, PaperStatus.newPaper);
    viewModel.dispose();
  });

  test('defer releases mutation after undo window', () async {
    final outbox = FakeTriageOutbox();
    final viewModel = createViewModel(outbox: outbox);

    await viewModel.submit(TriageAction.defer, scoreText: '6');
    expect(outbox.pendingSyncMutations, isEmpty);
    await Future<void>.delayed(const Duration(milliseconds: 40));

    expect(outbox.pendingSyncMutations.single.action, TriageAction.defer);
    expect(viewModel.state.showUndo, isFalse);
    viewModel.dispose();
  });

  test(
    'offline triage remains pending locally and does not call a provider',
    () async {
      final outbox = FakeTriageOutbox();
      final viewModel = createViewModel(isOffline: true, outbox: outbox);

      await viewModel.submit(TriageAction.accept, scoreText: '8');

      expect(outbox.pendingSyncMutations, hasLength(1));
      expect(viewModel.state.statusMessage, contains('Offline'));
      viewModel.dispose();
    },
  );

  test('invalid score blocks mutation when training help is enabled', () async {
    final outbox = FakeTriageOutbox();
    final viewModel = createViewModel(outbox: outbox);

    await viewModel.submit(TriageAction.accept, scoreText: '11');

    expect(outbox.stagedMutations, isEmpty);
    expect(viewModel.state.validationError, 'Masukkan skor minat 1-10.');
    viewModel.dispose();
  });

  test(
    'training help disabled uses proxy score without blocking action',
    () async {
      final outbox = FakeTriageOutbox();
      final viewModel = createViewModel(
        trainingHelpEnabled: false,
        outbox: outbox,
      );

      await viewModel.submit(TriageAction.accept);

      expect(outbox.pendingSyncMutations.single.scoreSource, 'proxy');
      expect(outbox.pendingSyncMutations.single.interestScore, isNull);
      viewModel.dispose();
    },
  );

  test('accept with unavailable quota becomes deferred', () async {
    final outbox = FakeTriageOutbox();
    final viewModel = createViewModel(
      outbox: outbox,
      policy: const TriagePolicy(
        undoWindow: Duration(milliseconds: 20),
        acceptQuotaAvailable: false,
      ),
    );

    await viewModel.submit(TriageAction.accept, scoreText: '9');

    expect(viewModel.state.paper.status, PaperStatus.deferred);
    expect(viewModel.state.showUndo, isTrue);
    expect(outbox.stagedMutations.single.action, TriageAction.defer);
    viewModel.dispose();
  });

  test('final papers never stage a new mutation', () async {
    for (final status in <PaperStatus>[
      PaperStatus.accepted,
      PaperStatus.rejected,
      PaperStatus.deferred,
    ]) {
      final outbox = FakeTriageOutbox();
      final viewModel = createViewModel(
        triagePaper: paper.copyWith(status: status),
        outbox: outbox,
      );

      await viewModel.submit(TriageAction.accept, scoreText: '8');
      await viewModel.submit(TriageAction.reject, scoreText: '8');
      await viewModel.submit(TriageAction.defer, scoreText: '8');

      expect(outbox.stagedMutations, isEmpty);
      expect(outbox.pendingSyncMutations, isEmpty);
      expect(viewModel.state.statusMessage, contains('aksi triase dikunci'));
      viewModel.dispose();
    }
  });

  test('new paper can stage all three triage actions', () async {
    for (final action in TriageAction.values) {
      final outbox = FakeTriageOutbox();
      final viewModel = createViewModel(outbox: outbox);

      await viewModel.submit(action, scoreText: '8');

      expect(
        outbox.stagedMutations.length + outbox.pendingSyncMutations.length,
        1,
      );
      viewModel.dispose();
    }
  });

  testWidgets('final paper action bar is disabled and accessible', (
    tester,
  ) async {
    final viewModel = createViewModel(
      triagePaper: paper.copyWith(status: PaperStatus.accepted),
    );
    await tester.pumpWidget(
      MaterialApp(home: TriageScreen(viewModel: viewModel)),
    );
    await tester.pump();

    expect(find.textContaining('aksi triase dikunci'), findsOneWidget);
    expect(
      find.bySemanticsLabel('Paper final; aksi triase dikunci'),
      findsOneWidget,
    );
    expect(
      tester
          .widget<FilledButton>(find.byKey(const ValueKey('triage-accept')))
          .onPressed,
      isNull,
    );
    expect(
      tester
          .widget<OutlinedButton>(find.byKey(const ValueKey('triage-reject')))
          .onPressed,
      isNull,
    );
    expect(
      tester
          .widget<OutlinedButton>(find.byKey(const ValueKey('triage-defer')))
          .onPressed,
      isNull,
    );
    viewModel.dispose();
  });

  testWidgets('triage screen exposes accessible actions and score field', (
    tester,
  ) async {
    final viewModel = createViewModel();
    await tester.pumpWidget(
      MaterialApp(home: TriageScreen(viewModel: viewModel)),
    );
    await tester.pump();

    expect(
      find.text('Reliable Retrieval for Small Research Teams'),
      findsOneWidget,
    );
    expect(find.byKey(const ValueKey('triage-score-field')), findsOneWidget);
    expect(find.byKey(const ValueKey('triage-accept')), findsOneWidget);
    expect(find.byKey(const ValueKey('triage-reject')), findsOneWidget);
    expect(find.byKey(const ValueKey('triage-defer')), findsOneWidget);
    expect(
      find.bySemanticsLabel('Aksi triase: Terima, Tolak, atau Tunda'),
      findsOneWidget,
    );
    viewModel.dispose();
  });
}
