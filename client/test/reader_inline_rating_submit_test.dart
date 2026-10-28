// Memastikan rating footer hanya dikirim setelah Submit dan menahan submit ganda.
import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/features/reader/reader_models.dart';
import 'package:cortex_research_client/features/reader/reader_screen.dart';
import 'package:cortex_research_client/features/reader/reader_view_model.dart';
import 'support/fake_repositories.dart';

/// Menguji draft dan hasil server melalui widget reader production.
void main() {
  testWidgets('footer sends only submitted score and blocks duplicates', (
    tester,
  ) async {
    final scores = <int>[];
    final response = Completer<ReaderRatingOutcome>();
    final report = ReaderReport(
      id: 'report-a',
      title: 'Rating report',
      authors: '',
      markdown: '# Rating report\n\nReadable body.',
      sourceUri: '',
      pdfUri: '',
    );
    final model = ReaderViewModel(
      reportId: report.id,
      repository: FakeReaderRepository(
        reports: [report],
        ratingHandler: (_, score) {
          scores.add(score);
          return response.future;
        },
      ),
    );
    await tester.pumpWidget(MaterialApp(home: ReaderScreen(viewModel: model)));
    await tester.pumpAndSettle();
    final submit = find.byKey(const ValueKey('reader-inline-rating-submit'));
    await tester.scrollUntilVisible(submit, 150);
    await tester.tap(find.byKey(const ValueKey('reader-inline-rating-4')));
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey('reader-inline-rating-8')));
    await tester.pump();
    expect(scores, isEmpty);
    await tester.tap(submit);
    await tester.pump();
    expect(scores, [8]);
    expect(tester.widget<FilledButton>(submit).onPressed, isNull);
    response.complete(ReaderRatingOutcome.saved());
    await tester.pumpAndSettle();
    expect(model.state.report!.rating, 8);
    await tester.pumpWidget(const SizedBox.shrink());
    model.dispose();
  });
}
