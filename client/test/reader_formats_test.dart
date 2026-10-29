// Memverifikasi sheet format reader: status nyata, aksi generate, dan kegagalan.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/features/reader/reader_models.dart';
import 'package:cortex_research_client/features/reader/reader_screen.dart';
import 'package:cortex_research_client/features/reader/reader_view_model.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_api.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_models.dart';

import 'support/fake_repositories.dart';
import 'support/fixtures.dart';

/// Menyajikan format tersimpan atau kegagalan sesuai skenario pengujian.
class _FormatsApi implements ReportFormatsApi {
  _FormatsApi({this.failFirst = false});

  final bool failFirst;
  int calls = 0;

  @override
  Future<ApiResult<ReportFormats>> listFormatsForPaper({
    required String paperId,
    required ApiRequestMetadata metadata,
  }) async {
    calls += 1;
    if (failFirst && calls == 1) {
      return ApiResult<ReportFormats>.failure(
        const ApiError(
          kind: ApiErrorKind.unexpected,
          statusCode: 0,
          message: 'offline',
        ),
      );
    }
    return ApiResult<ReportFormats>.success(
      ReportFormats(
        items: <ReportFormatItem>[
          ReportFormatItem(
            reportId: '44444444-4444-4444-4444-444444444444',
            pipelineVersion: proseSummaryV1,
            formatLabel: 'Prose Summary',
            generatedAt: DateTime.utc(2026, 10, 1),
          ),
        ],
      ),
    );
  }
}

Future<ReaderViewModel> _pump(
  WidgetTester tester, {
  required ReportFormatsApi api,
  required List<String> generated,
}) async {
  const paperId = '11111111-1111-1111-1111-111111111111';
  final report = ReaderReport(
    id: '33333333-3333-3333-3333-333333333333',
    paperId: paperId,
    title: 'Readable report',
    authors: 'Research team',
    markdown: '# Readable report\n\nA clear report body.',
    sourceUri: '',
    pdfUri: '',
    pipelineVersion: proseSummaryV1,
  );
  final viewModel = ReaderViewModel(
    repository: FakeReaderRepository(reports: <ReaderReport>[report]),
    reportId: report.id,
  );
  await tester.pumpWidget(
    MaterialApp(
      home: ReaderScreen(
        viewModel: viewModel,
        reportFormatsApi: api,
        reportMetadataFactory: ({String? idempotencyKey}) =>
            const ApiRequestMetadata(correlationId: 'corr-reader-formats'),
        onGenerateFormatRequested: (paper, version) =>
            generated.add('$paper:$version'),
      ),
    ),
  );
  await tester.pumpAndSettle();
  return viewModel;
}

void main() {
  setUp(() => ReaderFixtures.reportId);

  testWidgets('reading formats sheet only shows generated reports', (
    tester,
  ) async {
    final viewModel = await _pump(
      tester,
      api: _FormatsApi(),
      generated: <String>[],
    );

    await tester.tap(find.text('Formats'));
    await tester.pumpAndSettle();

    expect(find.text('READY'), findsOneWidget);
    expect(find.text('Prose Summary'), findsOneWidget);
    expect(find.text('CURRENT'), findsOneWidget);
    expect(find.text('Open now'), findsOneWidget);
    expect(find.text('NOT GENERATED'), findsNothing);
    expect(
      find.byKey(const ValueKey('generate-format-aspect_matrix_v1')),
      findsNothing,
    );
    expect(find.text('Generate'), findsNothing);
    expect(find.text('Generating'), findsNothing);
    viewModel.dispose();
  });

  testWidgets('generate action reports the requested version', (tester) async {
    final generated = <String>[];
    final viewModel = await _pump(
      tester,
      api: _FormatsApi(),
      generated: generated,
    );

    await tester.tap(find.byKey(const ValueKey('reader-more')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('reader-menu-generate')));
    await tester.pumpAndSettle();
    expect(find.text('Prose Summary'), findsNothing);
    await tester.tap(
      find.byKey(const ValueKey('generate-format-aspect_matrix_v1')),
    );
    await tester.pumpAndSettle();

    expect(generated, <String>[
      '11111111-1111-1111-1111-111111111111:$aspectMatrixV1',
    ]);
    expect(
      find.byKey(const ValueKey('generate-format-aspect_matrix_v1')),
      findsNothing,
    );
    viewModel.dispose();
  });

  testWidgets('formats failure can be retried', (tester) async {
    final api = _FormatsApi(failFirst: true);
    final viewModel = await _pump(tester, api: api, generated: <String>[]);

    await tester.tap(find.text('Formats'));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('reader-formats-error')), findsOneWidget);

    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();
    expect(find.text('Prose Summary'), findsOneWidget);
    expect(api.calls, 2);
    viewModel.dispose();
  });
}
