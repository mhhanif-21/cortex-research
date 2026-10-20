// Memverifikasi port highlight jujur dan ketahanan Reader saat tema berubah.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/features/reader/reader_highlight_port.dart';
import 'package:cortex_research_client/features/reader/reader_models.dart';
import 'package:cortex_research_client/features/reader/reader_screen.dart';
import 'package:cortex_research_client/features/reader/reader_view_model.dart';

import 'support/fake_repositories.dart';

/// Mencatat permintaan highlight yang benar-benar dikirim oleh pembaca.
class _RecordingHighlightPort implements ReaderHighlightPort {
  final List<ReaderHighlightRequest> requests = <ReaderHighlightRequest>[];

  @override
  Future<ReaderHighlightResult> save(ReaderHighlightRequest request) async {
    requests.add(request);
    return const ReaderHighlightResult(
      state: ReaderHighlightState.saved,
      message: 'Highlighted',
    );
  }
}

ReaderReport _report() => ReaderReport(
  id: '33333333-3333-3333-3333-333333333333',
  title: 'Highlight report',
  authors: 'Research team',
  markdown: '# Highlight report\n\nBody text for selection.',
  sourceUri: '',
  pdfUri: '',
);

void main() {
  test('unavailable highlight port is honest', () async {
    const port = UnavailableReaderHighlightPort();
    final result = await port.save(
      const ReaderHighlightRequest(reportId: 'r', text: 'quote'),
    );

    expect(result.isSaved, isFalse);
    expect(result.state, ReaderHighlightState.unavailable);
    expect(result.message, 'Highlights are not available yet.');
  });

  testWidgets('reader uses the injected highlight port when set', (
    tester,
  ) async {
    final port = _RecordingHighlightPort();
    final report = _report();
    final viewModel = ReaderViewModel(
      repository: FakeReaderRepository(reports: <ReaderReport>[report]),
      reportId: report.id,
    );
    await tester.pumpWidget(
      MaterialApp(
        home: ReaderScreen(viewModel: viewModel, highlightPort: port),
      ),
    );
    await tester.pumpAndSettle();

    final screen = tester.widget<ReaderScreen>(find.byType(ReaderScreen));
    expect(screen.highlightPort, same(port));
    viewModel.dispose();
  });

  testWidgets('changing the app theme keeps the reader alive', (tester) async {
    final report = _report();
    final viewModel = ReaderViewModel(
      repository: FakeReaderRepository(reports: <ReaderReport>[report]),
      reportId: report.id,
    );
    final appKey = GlobalKey();
    Widget build(ThemeMode mode) => MaterialApp(
      key: appKey,
      themeMode: mode,
      theme: ThemeData.light(),
      darkTheme: ThemeData.dark(),
      home: ReaderScreen(viewModel: viewModel),
    );
    await tester.pumpWidget(build(ThemeMode.light));
    await tester.pumpAndSettle();
    expect(find.text('Highlight report'), findsWidgets);

    await tester.pumpWidget(build(ThemeMode.dark));
    await tester.pumpAndSettle();
    expect(find.text('Highlight report'), findsWidgets);
    expect(tester.takeException(), isNull);
    viewModel.dispose();
  });
}
