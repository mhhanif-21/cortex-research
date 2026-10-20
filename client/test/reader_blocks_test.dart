// Memverifikasi blok terstruktur reader dan fallback markdown biasa.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/features/reader/reader_models.dart';
import 'package:cortex_research_client/features/reader/reader_screen.dart';
import 'package:cortex_research_client/features/reader/reader_view_model.dart';

import 'support/fake_repositories.dart';

Future<ReaderViewModel> _pump(WidgetTester tester, String markdown) async {
  final report = ReaderReport(
    id: '33333333-3333-3333-3333-333333333333',
    title: 'Structured report',
    authors: 'Research team',
    markdown: '# Structured report\n\n$markdown',
    sourceUri: '',
    pdfUri: '',
  );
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
  testWidgets('renders terms, pros and cons, callout, and lists', (
    tester,
  ) async {
    final viewModel = await _pump(tester, '''
**Router** — A small network that scores each block for a query.

## Strengths and weaknesses

+ Keeps quality close to full attention.
\u2212 Needs retraining for each new domain.

> [!critical] Check this against the paper
> The router size is estimated from the appendix.

## Key takeaways

- A small router picks which blocks each query reads.
- Quality stays close to full attention.

## How it works

1. Split each document into blocks.
2. Score every block against the query.
''');

    expect(find.byKey(const ValueKey('reader-term-1')), findsOneWidget);
    expect(find.text('Router'), findsOneWidget);
    expect(find.textContaining('A small network that scores'), findsOneWidget);
    expect(find.byKey(const ValueKey('reader-proscons-3')), findsOneWidget);
    expect(find.text('+'), findsWidgets);
    expect(find.text('\u2212'), findsWidgets);
    expect(find.byKey(const ValueKey('reader-callout-5')), findsOneWidget);
    expect(find.text('CHECK THIS AGAINST THE PAPER'), findsOneWidget);
    await tester.scrollUntilVisible(
      find.byKey(const ValueKey('reader-list-7')),
      200,
      scrollable: find.byType(Scrollable).first,
    );
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('reader-list-7')), findsOneWidget);
    expect(find.text('Key takeaways'), findsWidgets);
    viewModel.dispose();
  });

  testWidgets('falls back to plain markdown without structured markers', (
    tester,
  ) async {
    final viewModel = await _pump(tester, '''
A plain paragraph stays a paragraph.

- A plain bullet stays a bullet.
- Another plain bullet.
''');

    expect(
      find.textContaining('plain paragraph stays a paragraph'),
      findsOneWidget,
    );
    expect(find.byKey(const ValueKey('reader-term-1')), findsNothing);
    expect(find.byKey(const ValueKey('reader-callout-2')), findsNothing);
    expect(find.text('A plain bullet stays a bullet.'), findsOneWidget);
    expect(find.byKey(const ValueKey('reader-list-2')), findsOneWidget);
    viewModel.dispose();
  });

  testWidgets('numbered equation shows its tag and untagged stays plain', (
    tester,
  ) async {
    final viewModel = await _pump(tester, '''
\$\$score(q, b) = softmax(W [q; b]) \\tag{1}\$\$

\$\$a + b = c\$\$
''');

    expect(find.byKey(const ValueKey('reader-equation-1')), findsOneWidget);
    expect(
      find.byKey(const ValueKey('reader-equation-number-1')),
      findsOneWidget,
    );
    expect(find.text('(1)'), findsOneWidget);
    expect(
      find.byKey(const ValueKey('reader-equation-number-3')),
      findsNothing,
    );
    viewModel.dispose();
  });
}
