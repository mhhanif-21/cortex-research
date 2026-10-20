// Memverifikasi kartu figur reader: label, aksi jujur, viewer, dan retry.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/features/reader/reader_models.dart';
import 'package:cortex_research_client/features/reader/reader_preferences.dart';
import 'package:cortex_research_client/features/reader/reader_screen.dart';
import 'package:cortex_research_client/features/reader/reader_view_model.dart';

import 'support/fake_repositories.dart';

ReaderReport _report({
  bool available = true,
  String? assetPath,
  String pdfUri = 'https://arxiv.org/pdf/2502.07071',
}) {
  return ReaderReport(
    id: '33333333-3333-3333-3333-333333333333',
    title: 'Readable report',
    authors: 'Research team',
    markdown: '# Readable report\n\nA short body.',
    sourceUri: 'https://arxiv.org/abs/2502.07071',
    pdfUri: pdfUri,
    assetBaseUri: Uri.parse(
      'https://example.test/v1/reports/'
      '33333333-3333-3333-3333-333333333333/assets/',
    ),
    figures: <ReaderFigure>[
      ReaderFigure(
        id: 'figure-1',
        caption: 'Arsitektur retrieval.',
        available: available,
        assetPath: assetPath,
      ),
      ReaderFigure(id: 'figure-2', caption: 'Hasil evaluasi.'),
    ],
  );
}

class _RecordingLinkOpener implements ExternalLinkOpener {
  final List<String> opened = <String>[];

  @override
  Future<void> open(String uri) async => opened.add(uri);
}

Future<ReaderViewModel> _pump(
  WidgetTester tester, {
  required ReaderReport report,
  ExternalLinkOpener? opener,
}) async {
  final viewModel = ReaderViewModel(
    repository: FakeReaderRepository(reports: <ReaderReport>[report]),
    reportId: report.id,
  );
  await tester.pumpWidget(
    MaterialApp(
      home: ReaderScreen(
        viewModel: viewModel,
        externalLinkOpener: opener ?? const NoopExternalLinkOpener(),
      ),
    ),
  );
  await tester.pumpAndSettle();
  return viewModel;
}

void main() {
  testWidgets('figure card shows label, counter, and honest save action', (
    tester,
  ) async {
    final opener = _RecordingLinkOpener();
    final viewModel = await _pump(
      tester,
      report: _report(
        assetPath:
            '/v1/reports/33333333-3333-3333-3333-333333333333/'
            'assets/44444444-4444-4444-4444-444444444444',
      ),
      opener: opener,
    );

    expect(
      find.byKey(const ValueKey('reader-figure-label-figure-1')),
      findsOneWidget,
    );
    expect(
      find.byKey(const ValueKey('reader-figure-save-figure-1')),
      findsOneWidget,
    );
    final save = tester.widget<IconButton>(
      find.byKey(const ValueKey('reader-figure-save-figure-1')),
    );
    expect(save.onPressed, isNull);
    expect(find.text('Open in paper'), findsWidgets);
    viewModel.dispose();
  });

  testWidgets('open in paper uses the external-link boundary', (tester) async {
    final opener = _RecordingLinkOpener();
    final viewModel = await _pump(
      tester,
      report: _report(
        assetPath:
            '/v1/reports/33333333-3333-3333-3333-333333333333/'
            'assets/44444444-4444-4444-4444-444444444444',
      ),
      opener: opener,
    );

    await tester.tap(find.byKey(const ValueKey('reader-figure-open-figure-1')));
    await tester.pumpAndSettle();
    expect(opener.opened, <String>['https://arxiv.org/pdf/2502.07071']);
    viewModel.dispose();
  });

  testWidgets('viewer shows the figure counter', (tester) async {
    final viewModel = await _pump(
      tester,
      report: _report(
        assetPath:
            '/v1/reports/33333333-3333-3333-3333-333333333333/'
            'assets/44444444-4444-4444-4444-444444444444',
      ),
    );

    await tester.tap(find.byKey(const ValueKey('reader-figure-zoom-figure-1')));
    await tester.pumpAndSettle();
    expect(
      find.byKey(const ValueKey('reader-figure-viewer-counter')),
      findsOneWidget,
    );
    expect(find.text('Figure 1 of 2'), findsOneWidget);
    await tester.tap(find.byIcon(Icons.close_rounded));
    await tester.pumpAndSettle();
    viewModel.dispose();
  });

  testWidgets('unavailable figure offers retry without stopping the report', (
    tester,
  ) async {
    final viewModel = await _pump(tester, report: _report(available: false));

    expect(
      find.byKey(const ValueKey('reader-figure-retry-figure-1')),
      findsOneWidget,
    );
    expect(find.textContaining('Readable report'), findsWidgets);
    await tester.tap(
      find.byKey(const ValueKey('reader-figure-retry-figure-1')),
    );
    await tester.pumpAndSettle();
    expect(find.textContaining('Figure unavailable'), findsWidgets);
    viewModel.dispose();
  });

  testWidgets('sepia theme tints the figure card surface', (tester) async {
    final store = ReaderPreferencesStore(
      repository: FakeReaderPreferencesRepository(),
    );
    await store.restore();
    await store.setTheme(ReaderTheme.sepia);
    final report = _report(available: false);
    final viewModel = ReaderViewModel(
      repository: FakeReaderRepository(reports: <ReaderReport>[report]),
      reportId: report.id,
      preferencesStore: store,
    );
    await tester.pumpWidget(
      MaterialApp(home: ReaderScreen(viewModel: viewModel)),
    );
    await tester.pumpAndSettle();

    final card = tester.widget<Container>(
      find.byKey(const ValueKey('reader-figure-figure-1')),
    );
    final decoration = card.decoration! as BoxDecoration;
    final tokens = ReaderThemeTokens.forTheme(ReaderTheme.sepia);
    expect(decoration.color, tokens.surface);
    viewModel.dispose();
  });
}
