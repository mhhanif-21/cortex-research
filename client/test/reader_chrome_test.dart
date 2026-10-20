// Memverifikasi chrome pembaca: menu More, aksi jujur, dan konfirmasi hapus.
// Skenario mencakup item nonaktif tanpa data, aksi nyata, dan pembatalan hapus.

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/features/export/export_port.dart';
import 'package:cortex_research_client/features/reader/reader_models.dart';
import 'package:cortex_research_client/features/reader/reader_screen.dart';
import 'package:cortex_research_client/features/reader/reader_view_model.dart';

import 'support/fake_repositories.dart';
import 'support/fixtures.dart';

const _reportId = ReaderFixtures.reportId;

Future<void> _tapMenu(WidgetTester tester, String key) async {
  final finder = find.byKey(ValueKey(key));
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

Future<void> _openMenu(WidgetTester tester) async {
  await tester.tap(find.byKey(const ValueKey('reader-more')));
  await tester.pumpAndSettle();
}

class _RecordingLinkOpener implements ExternalLinkOpener {
  final List<String> opened = <String>[];

  @override
  Future<void> open(String uri) async {
    opened.add(uri);
  }
}

class _RecordingExportPort implements ExportPort {
  final List<String> requestedReportIds = <String>[];

  @override
  Future<ExportJobSnapshot> requestExport({
    required String reportId,
    required ExportOptions options,
  }) async {
    requestedReportIds.add(reportId);
    return const ExportJobSnapshot(
      state: ExportJobState.ready,
      jobId: 'job-reader',
    );
  }

  @override
  Future<ExportJobSnapshot> loadStatus({required String jobId}) async =>
      const ExportJobSnapshot(state: ExportJobState.ready, jobId: 'job-reader');
}

ReaderReport _report({String sourceUri = ''}) => ReaderReport(
  id: _reportId,
  title: 'Reliable Retrieval for Small Research Teams',
  authors: 'A. Rahman, B. Lee',
  markdown: '## Ringkasan\n\nSistem retrieval ini meningkatkan cakupan.',
  sourceUri: sourceUri,
  pdfUri: '',
);

Future<ReaderViewModel> _pumpReader(
  WidgetTester tester, {
  ReaderReport? report,
  ExternalLinkOpener? opener,
  ExportPort? exportPort,
  VoidCallback? onReportProblem,
}) async {
  final target = report ?? ReaderFixtures.reports().first;
  final viewModel = ReaderViewModel(
    repository: FakeReaderRepository(reports: <ReaderReport>[target]),
    reportId: target.id,
  );
  await tester.pumpWidget(
    MaterialApp(
      home: ReaderScreen(
        viewModel: viewModel,
        externalLinkOpener: opener ?? const NoopExternalLinkOpener(),
        exportPort: exportPort,
        onReportProblem: onReportProblem,
      ),
    ),
  );
  await tester.pumpAndSettle();
  return viewModel;
}

void main() {
  testWidgets('more menu lists board actions and disables missing data', (
    tester,
  ) async {
    final viewModel = await _pumpReader(tester, report: _report());

    await _openMenu(tester);

    for (final key in <String>[
      'reader-menu-open-original',
      'reader-menu-copy-link',
      'reader-menu-share',
      'reader-menu-export',
      'reader-menu-rate',
      'reader-menu-generate',
      'reader-menu-problem',
      'reader-menu-delete',
      'reader-menu-cancel',
    ]) {
      expect(find.byKey(ValueKey(key)), findsOneWidget, reason: key);
    }
    expect(find.text('Sharing is not available yet.'), findsOneWidget);
    expect(find.text('PDF export is not available yet.'), findsOneWidget);
    expect(find.text('Not rated'), findsOneWidget);
    viewModel.dispose();
  });

  testWidgets('more menu opens the original and copies the link', (
    tester,
  ) async {
    final opener = _RecordingLinkOpener();
    final viewModel = await _pumpReader(
      tester,
      report: _report(sourceUri: 'https://arxiv.org/abs/2502.07071'),
      opener: opener,
    );

    final clipboardCalls = <MethodCall>[];
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(SystemChannels.platform, (call) async {
          clipboardCalls.add(call);
          return null;
        });
    addTearDown(
      () => TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
          .setMockMethodCallHandler(SystemChannels.platform, null),
    );

    await _openMenu(tester);
    await _tapMenu(tester, 'reader-menu-open-original');
    expect(opener.opened, <String>['https://arxiv.org/abs/2502.07071']);

    await _openMenu(tester);
    await _tapMenu(tester, 'reader-menu-copy-link');
    final copyCall = clipboardCalls.lastWhere(
      (call) => call.method == 'Clipboard.setData',
    );
    expect(
      (copyCall.arguments as Map<Object?, Object?>)['text'],
      'https://arxiv.org/abs/2502.07071',
    );
    viewModel.dispose();
  });

  testWidgets('more menu export opens the export options sheet', (
    tester,
  ) async {
    final exportPort = _RecordingExportPort();
    final viewModel = await _pumpReader(tester, exportPort: exportPort);

    await _openMenu(tester);
    await _tapMenu(tester, 'reader-menu-export');

    expect(find.byKey(const ValueKey('export-options')), findsOneWidget);
    viewModel.dispose();
  });

  testWidgets('more menu report a problem uses the injected callback', (
    tester,
  ) async {
    var problems = 0;
    final viewModel = await _pumpReader(
      tester,
      onReportProblem: () => problems += 1,
    );

    await _openMenu(tester);
    await _tapMenu(tester, 'reader-menu-problem');
    expect(problems, 1);
    viewModel.dispose();
  });

  testWidgets('more menu delete asks for confirmation and deletes', (
    tester,
  ) async {
    final target = ReaderFixtures.reports().first;
    final repository = FakeReaderRepository(reports: <ReaderReport>[target]);
    final viewModel = ReaderViewModel(
      repository: repository,
      reportId: target.id,
    );
    await tester.pumpWidget(
      MaterialApp(home: ReaderScreen(viewModel: viewModel)),
    );
    await tester.pumpAndSettle();

    await _openMenu(tester);
    await _tapMenu(tester, 'reader-menu-delete');
    await tester.tap(find.byKey(const ValueKey('reader-menu-delete-cancel')));
    await tester.pumpAndSettle();
    expect(repository.deletedReportIds, isEmpty);

    await _openMenu(tester);
    await _tapMenu(tester, 'reader-menu-delete');
    await tester.tap(find.byKey(const ValueKey('reader-menu-delete-confirm')));
    await tester.pumpAndSettle();
    expect(repository.deletedReportIds, <String>[target.id]);
    viewModel.dispose();
  });
}
