// Memverifikasi alur export PDF, konfirmasi Export requested, dan entry Reader.
// Skenario mencakup opsi, progres, siap, gagal, belum tersedia, dan enam tema.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/features/export/export_pdf_flow.dart';
import 'package:cortex_research_client/features/export/export_pdf_screen.dart';
import 'package:cortex_research_client/features/export/export_port.dart';
import 'package:cortex_research_client/features/export/export_report_context.dart';
import 'package:cortex_research_client/features/help/account_data_port.dart';
import 'package:cortex_research_client/features/help/help_privacy_data_screen.dart';
import 'package:cortex_research_client/features/reader/reader_models.dart';
import 'package:cortex_research_client/features/reader/reader_screen.dart';
import 'package:cortex_research_client/features/reader/reader_view_model.dart';

import 'support/fake_repositories.dart';
import 'support/fixtures.dart';
import 'support/theme_conformance.dart';

const _report = ExportReportContext(
  reportId: '11111111-1111-1111-1111-111111111111',
  title: 'Routing Sparse Attention for Long-Context Retrieval',
  pipelineVersion: 'aspect_matrix_v2',
  arxivId: '2610.04821',
  category: 'cs.IR',
  readMinutes: 9,
  highlightCount: 3,
  estimatedPages: 6,
);

class _RecordingExportPort implements ExportPort {
  _RecordingExportPort({this.requests = const <ExportJobSnapshot>[]});

  final List<ExportJobSnapshot> requests;
  final List<ExportOptions> capturedOptions = <ExportOptions>[];
  final List<String> statusJobIds = <String>[];
  int _index = 0;

  @override
  Future<ExportJobSnapshot> requestExport({
    required String reportId,
    required ExportOptions options,
  }) async {
    capturedOptions.add(options);
    final snapshot = requests[_index.clamp(0, requests.length - 1)];
    _index += 1;
    return snapshot;
  }

  @override
  Future<ExportJobSnapshot> loadStatus({required String jobId}) async {
    statusJobIds.add(jobId);
    final snapshot = requests[_index.clamp(0, requests.length - 1)];
    _index += 1;
    return snapshot;
  }
}

class _ReadyAccountDataPort implements AccountDataPort {
  @override
  Future<AccountDataSnapshot> requestExport() async =>
      const AccountDataSnapshot(state: AccountDataState.ready);

  @override
  Future<AccountDataSnapshot> deleteAccount({
    required String confirmation,
  }) async => const AccountDataSnapshot(state: AccountDataState.unavailable);
}

void main() {
  testWidgets('export options render on all six theme combinations', (
    tester,
  ) async {
    await pumpForAllThemes(
      tester,
      (_) => Scaffold(
        body: SingleChildScrollView(
          child: ExportPdfFlow(
            port: const UnavailableExportPort(),
            report: _report,
          ),
        ),
      ),
    );
    expect(find.byKey(const ValueKey('export-options')), findsOneWidget);
  });

  testWidgets('export options at text scale 1.3 do not overflow', (
    tester,
  ) async {
    await pumpForAllThemes(
      tester,
      (_) => Scaffold(
        body: SingleChildScrollView(
          child: ExportPdfFlow(
            port: const UnavailableExportPort(),
            report: _report,
          ),
        ),
      ),
      textScale: 1.3,
    );
    expect(tester.takeException(), isNull);
  });

  testWidgets('create PDF sends the selected options to the port', (
    tester,
  ) async {
    final port = _RecordingExportPort(
      requests: const <ExportJobSnapshot>[
        ExportJobSnapshot(state: ExportJobState.ready, jobId: 'job-1'),
      ],
    );
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: ExportPdfFlow(port: port, report: _report),
          ),
        ),
      ),
    );

    await tester.tap(
      find.byKey(const ValueKey('export-appearance-Match my theme')),
    );
    await tester.pump();
    await tester.tap(find.text('Letter'));
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey('export-create')));
    await tester.pumpAndSettle();

    expect(port.capturedOptions, hasLength(1));
    final options = port.capturedOptions.single;
    expect(options.pipelineVersion, 'aspect_matrix_v2');
    expect(options.appearance, ExportAppearance.matchTheme);
    expect(options.pageSize, ExportPageSize.letter);
    expect(options.includeHighlights, isTrue);
    expect(options.includeFigures, isTrue);
  });

  testWidgets('unavailable port keeps the flow honest without a file', (
    tester,
  ) async {
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: ExportPdfFlow(
              port: const UnavailableExportPort(),
              report: _report,
            ),
          ),
        ),
      ),
    );

    await tester.tap(find.byKey(const ValueKey('export-create')));
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('export-unavailable')), findsOneWidget);
    expect(find.byKey(const ValueKey('export-ready')), findsNothing);
    expect(find.textContaining('not available yet'), findsOneWidget);
  });

  testWidgets('ready state exposes real file details and file actions', (
    tester,
  ) async {
    final port = _RecordingExportPort(
      requests: <ExportJobSnapshot>[
        ExportJobSnapshot(
          state: ExportJobState.ready,
          jobId: 'job-2',
          fileName: 'Routing Sparse Attention - Aspect Matrix.pdf',
          pageCount: 6,
          downloadUrl: Uri.parse('https://files.example.com/report.pdf'),
        ),
      ],
    );
    var opened = 0;
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: ExportPdfFlow(
              port: port,
              report: _report,
              onOpen: () => opened += 1,
            ),
          ),
        ),
      ),
    );

    await tester.tap(find.byKey(const ValueKey('export-create')));
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('export-ready')), findsOneWidget);
    expect(
      find.text('Routing Sparse Attention - Aspect Matrix.pdf'),
      findsOneWidget,
    );
    expect(find.textContaining('6 pages'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('export-ready-open')));
    expect(opened, 1);
  });

  testWidgets('running job polls status until it becomes ready', (
    tester,
  ) async {
    final port = _RecordingExportPort(
      requests: <ExportJobSnapshot>[
        const ExportJobSnapshot(state: ExportJobState.running, jobId: 'job-3'),
        const ExportJobSnapshot(state: ExportJobState.running, jobId: 'job-3'),
        ExportJobSnapshot(
          state: ExportJobState.ready,
          jobId: 'job-3',
          fileName: 'ready.pdf',
          downloadUrl: Uri.parse('https://files.example.com/ready.pdf'),
        ),
      ],
    );
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: ExportPdfFlow(port: port, report: _report),
          ),
        ),
      ),
    );

    await tester.tap(find.byKey(const ValueKey('export-create')));
    await tester.pump();
    expect(find.byKey(const ValueKey('export-progress')), findsOneWidget);

    await tester.pump(const Duration(milliseconds: 1300));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 1300));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('export-ready')), findsOneWidget);
    expect(port.statusJobIds, contains('job-3'));
  });

  testWidgets('failed job retries and can drop figures', (tester) async {
    final port = _RecordingExportPort(
      requests: const <ExportJobSnapshot>[
        ExportJobSnapshot(
          state: ExportJobState.failed,
          message: 'A figure took too long to prepare.',
        ),
        ExportJobSnapshot(state: ExportJobState.failed, message: 'failed'),
      ],
    );
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: ExportPdfFlow(port: port, report: _report),
          ),
        ),
      ),
    );

    await tester.tap(find.byKey(const ValueKey('export-create')));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('export-failed')), findsOneWidget);
    expect(find.textContaining('too long'), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('export-failed-retry')));
    await tester.pumpAndSettle();
    expect(port.capturedOptions, hasLength(2));

    await tester.tap(find.byKey(const ValueKey('export-failed-no-figures')));
    await tester.pumpAndSettle();
    expect(port.capturedOptions.last.includeFigures, isFalse);
  });

  testWidgets('export job screen reports unavailable job from deep link', (
    tester,
  ) async {
    await tester.pumpWidget(
      const MaterialApp(home: ExportJobScreen(jobId: 'job-9')),
    );
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('export-unavailable')), findsOneWidget);
  });

  testWidgets('privacy export shows the requested confirmation when ready', (
    tester,
  ) async {
    await tester.pumpWidget(
      MaterialApp(home: PrivacyDataScreen(port: _ReadyAccountDataPort())),
    );
    await tester.tap(find.byKey(const ValueKey('privacy-data-export')));
    await tester.pumpAndSettle();

    expect(find.text('Export requested'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('export-requested-ok')));
    await tester.pumpAndSettle();
    expect(find.text('Export requested'), findsNothing);
  });

  testWidgets('reader shows the export action when an export port is present', (
    tester,
  ) async {
    final report = ReaderFixtures.reports().first;
    final viewModel = ReaderViewModel(
      repository: FakeReaderRepository(reports: <ReaderReport>[report]),
      reportId: report.id,
    );
    await tester.pumpWidget(
      MaterialApp(
        home: ReaderScreen(
          viewModel: viewModel,
          exportPort: const UnavailableExportPort(),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Export'), findsOneWidget);
    await tester.tap(find.text('Export'));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('export-options')), findsOneWidget);
    viewModel.dispose();
  });
}
