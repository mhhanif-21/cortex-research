// Memverifikasi dialog penilaian report: label, simpan nyata, batal, dan gagal.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/features/reader/reader_models.dart';
import 'package:cortex_research_client/features/reader/reader_screen.dart';
import 'package:cortex_research_client/features/reader/reader_view_model.dart';

import 'support/fake_repositories.dart';
import 'support/fixtures.dart';

Future<ReaderViewModel> _pump(
  WidgetTester tester, {
  List<String>? ratedIds,
  List<int>? ratedScores,
  ReaderRatingOutcome? outcome,
}) async {
  final report = ReaderFixtures.reports().first;
  final repository = FakeReaderRepository(
    reports: <ReaderReport>[report],
    ratingHandler: (reportId, rating) async {
      ratedIds?.add(reportId);
      ratedScores?.add(rating);
      return outcome ?? ReaderRatingOutcome.saved();
    },
  );
  final viewModel = ReaderViewModel(
    repository: repository,
    reportId: report.id,
  );
  await tester.pumpWidget(
    MaterialApp(home: ReaderScreen(viewModel: viewModel)),
  );
  await tester.pumpAndSettle();
  return viewModel;
}

void main() {
  testWidgets('rating dialog shows board labels and saves a real score', (
    tester,
  ) async {
    final ids = <String>[];
    final scores = <int>[];
    final viewModel = await _pump(tester, ratedIds: ids, ratedScores: scores);

    await tester.tap(find.text('Rate'));
    await tester.pumpAndSettle();
    expect(find.text('Rate this report'), findsOneWidget);
    expect(find.text('1 · Not useful'), findsOneWidget);
    expect(find.text('10 · Very useful'), findsOneWidget);
    expect(
      tester.widget<Text>(find.byKey(const ValueKey('reader-rate-value'))).data,
      '9 / 10',
    );

    final six = find.byKey(const ValueKey('reader-rate-6'));
    await tester.ensureVisible(six);
    await tester.tap(six);
    await tester.pumpAndSettle();
    expect(
      tester.widget<Text>(find.byKey(const ValueKey('reader-rate-value'))).data,
      '6 / 10',
    );

    final save = find.byKey(const ValueKey('reader-rate-save'));
    await tester.ensureVisible(save);
    await tester.tap(save);
    await tester.pumpAndSettle();

    expect(scores, <int>[6]);
    expect(ids, <String>[viewModel.state.report!.id]);
    expect(viewModel.state.report?.rating, 6);
    expect(find.byKey(const ValueKey('reader-rate-save')), findsNothing);
    viewModel.dispose();
  });

  testWidgets('cancel keeps the previous rating without calling the server', (
    tester,
  ) async {
    final scores = <int>[];
    final viewModel = await _pump(tester, ratedScores: scores);

    await tester.tap(find.text('Rate'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('reader-rate-7')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('reader-rate-cancel')));
    await tester.pumpAndSettle();

    expect(scores, isEmpty);
    expect(viewModel.state.report?.rating, 9);
    viewModel.dispose();
  });

  testWidgets('failed save stays open and reports honestly', (tester) async {
    final viewModel = await _pump(
      tester,
      outcome: ReaderRatingOutcome.failed(),
    );

    await tester.tap(find.text('Rate'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('reader-rate-4')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('reader-rate-save')));
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('reader-rate-error')), findsOneWidget);
    expect(find.text('Rating could not be saved.'), findsWidgets);
    expect(find.byKey(const ValueKey('reader-rate-save')), findsOneWidget);
    viewModel.dispose();
  });
}
