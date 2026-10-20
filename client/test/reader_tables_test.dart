// Memverifikasi tabel reader: mode tabel, mode kartu, perluasan, dan salin.

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/features/reader/reader_models.dart';
import 'package:cortex_research_client/features/reader/reader_screen.dart';
import 'package:cortex_research_client/features/reader/reader_view_model.dart';

import 'support/fake_repositories.dart';

const _tableIndex = 1;

Future<ReaderViewModel> _pump(WidgetTester tester) async {
  final report = ReaderReport(
    id: '33333333-3333-3333-3333-333333333333',
    title: 'Readable report',
    authors: 'Research team',
    markdown:
        '# Readable report\n\n'
        '| Metrik | Nilai | Catatan tambahan |\n'
        '| --- | --- | --- |\n'
        '| Coverage | 0.91 | naik |\n'
        '| Precision | 0.88 | stabil |\n',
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
  testWidgets('table shows label, modes, and swipe hint', (tester) async {
    final viewModel = await _pump(tester);

    expect(
      find.byKey(const ValueKey('reader-table-$_tableIndex')),
      findsOneWidget,
    );
    expect(
      find.byKey(const ValueKey('reader-table-label-$_tableIndex')),
      findsOneWidget,
    );
    expect(find.text('Swipe to see more columns.'), findsOneWidget);
    expect(
      find.byKey(const ValueKey('reader-table-recommended')),
      findsNothing,
    );
    viewModel.dispose();
  });

  testWidgets('cards mode shows the same attribute and value pairs', (
    tester,
  ) async {
    final viewModel = await _pump(tester);

    await tester.tap(
      find.byKey(const ValueKey('reader-table-mode-cards-$_tableIndex')),
    );
    await tester.pumpAndSettle();

    expect(
      find.byKey(const ValueKey('reader-table-card-$_tableIndex-1')),
      findsOneWidget,
    );
    expect(find.text('Coverage'), findsWidgets);
    expect(find.text('0.91'), findsOneWidget);
    expect(find.text('Swipe to see more columns.'), findsNothing);
    viewModel.dispose();
  });

  testWidgets('expand opens the full viewer with zoom and fit width', (
    tester,
  ) async {
    final viewModel = await _pump(tester);

    await tester.tap(
      find.byKey(const ValueKey('reader-table-expand-$_tableIndex')),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('reader-table-viewer')), findsOneWidget);
    expect(find.byKey(const ValueKey('reader-table-zoom-in')), findsOneWidget);
    expect(find.byKey(const ValueKey('reader-table-fit')), findsOneWidget);
    expect(
      find.byKey(const ValueKey('reader-table-viewer-copy')),
      findsOneWidget,
    );

    await tester.tap(find.byKey(const ValueKey('reader-table-zoom-in')));
    await tester.pumpAndSettle();
    expect(find.text('Zoom 125%'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('reader-table-fit')));
    await tester.pumpAndSettle();
    expect(find.text('Zoom 100%'), findsOneWidget);
    viewModel.dispose();
  });

  testWidgets('copy puts the table rows on the clipboard', (tester) async {
    final copied = <String>[];
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
      SystemChannels.platform,
      (call) async {
        if (call.method == 'Clipboard.setData') {
          copied.add(
            (call.arguments as Map<Object?, Object?>)['text']! as String,
          );
        }
        return null;
      },
    );
    final viewModel = await _pump(tester);

    await tester.tap(
      find.byKey(const ValueKey('reader-table-copy-$_tableIndex')),
    );
    await tester.pumpAndSettle();

    expect(copied, hasLength(1));
    expect(copied.first, contains('Metrik\tNilai'));
    expect(copied.first, contains('Coverage\t0.91'));
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
      SystemChannels.platform,
      null,
    );
    viewModel.dispose();
  });
}
