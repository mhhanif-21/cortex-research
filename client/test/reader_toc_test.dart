// Memverifikasi daftar isi: persentase baca, sisa menit, menit per bagian,
// lompat ke bagian, dan state tanpa heading.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/features/reader/reader_models.dart';
import 'package:cortex_research_client/features/reader/reader_screen.dart';
import 'package:cortex_research_client/features/reader/reader_view_model.dart';

import 'support/fake_repositories.dart';
import 'support/fixtures.dart';

ReaderReport _report(String markdown) => ReaderReport(
  id: '11111111-1111-1111-1111-111111111111',
  title: 'Reliable Retrieval for Small Research Teams',
  authors: 'A. Rahman, B. Lee',
  formatLabel: 'Prose Summary',
  markdown: markdown,
  sourceUri: '',
  pdfUri: '',
);

Future<ReaderViewModel> _pump(WidgetTester tester, ReaderReport report) async {
  final viewModel = ReaderViewModel(
    repository: FakeReaderRepository(reports: <ReaderReport>[report]),
    reportId: report.id,
  );
  await tester.pumpWidget(
    MaterialApp(home: ReaderScreen(viewModel: viewModel)),
  );
  await tester.pumpAndSettle();
  return viewModel;
}

void main() {
  testWidgets('contents shows real read progress and section minutes', (
    tester,
  ) async {
    final report = ReaderFixtures.reports().first;
    final viewModel = await _pump(tester, report);

    await tester.tap(find.text('Contents'));
    await tester.pumpAndSettle();

    final progress = tester.widget<Text>(
      find.byKey(const ValueKey('reader-toc-progress')),
    );
    expect(progress.data, contains('% read'));
    expect(progress.data, contains('min left'));
    expect(find.text('Ringkasan'), findsWidgets);
    expect(find.text('Metode'), findsWidgets);
    expect(find.textContaining(RegExp(r'^\d+ min$')), findsWidgets);
    viewModel.dispose();
  });

  testWidgets('contents jumps to the measured heading offset', (tester) async {
    final report = _report('''# Title

## First section

${'First section content. ' * 80}

## Second section

${'Second section content. ' * 120}
''');
    final viewModel = await _pump(tester, report);

    await tester.tap(find.text('Contents'));
    await tester.pumpAndSettle();
    final secondIndex = find.byKey(const ValueKey('reader-toc-3'));
    expect(secondIndex, findsOneWidget);
    final scrollView = tester.widget<CustomScrollView>(
      find.byKey(const ValueKey('reader-scroll')),
    );
    final before = scrollView.controller!.offset;
    await tester.tap(secondIndex);
    await tester.pumpAndSettle();
    final after = scrollView.controller!.offset;
    expect(after, greaterThan(before));
    viewModel.dispose();
  });

  testWidgets('contents explains a report without headings', (tester) async {
    final report = _report('Plain paragraph without any heading.');
    final viewModel = await _pump(tester, report);

    await tester.tap(find.text('Contents'));
    await tester.pumpAndSettle();
    expect(find.text('No headings found in report.'), findsOneWidget);
    viewModel.dispose();
  });
}
