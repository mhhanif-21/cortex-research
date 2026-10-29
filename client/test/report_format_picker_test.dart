// Purpose: memverifikasi format tersimpan dan opsi format baru pada pemilih.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:cortex_research_client/core/api/api_models.dart';
import 'package:cortex_research_client/features/library/report_format_picker.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_api.dart';
import 'package:cortex_research_client/features/report_pipeline/report_pipeline_models.dart';

void main() {
  testWidgets('reading picker only shows saved formats', (tester) async {
    final api = _FormatApi();
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: ReportFormatPicker(
            paperId: '11111111-1111-1111-1111-111111111111',
            api: api,
            metadataFactory: ({String? idempotencyKey}) =>
                const ApiRequestMetadata(correlationId: 'corr-format'),
            onOpenReport: (_) {},
            onGenerateFormat: (_) {},
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Available formats'), findsOneWidget);
    expect(find.text('Prose Summary'), findsOneWidget);
    expect(find.text('Generate another format'), findsNothing);
    expect(
      find.byKey(const ValueKey('generate-format-prose_summary_v1')),
      findsNothing,
    );
    expect(
      find.byKey(const ValueKey('generate-format-aspect_matrix_v1')),
      findsNothing,
    );
  });
  for (final count in [0, 1, 5]) {
    testWidgets('generation offers only missing formats with $count saved', (
      tester,
    ) async {
      final formats = supportedPipelineVersions
          .take(count)
          .map(
            (version) => ReportFormatItem(
              reportId: 'report-$version',
              pipelineVersion: version,
              formatLabel: reportFormatLabels[version]!,
              generatedAt: DateTime.utc(2026, 10, 29),
            ),
          )
          .toList();
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: ReportFormatPicker(
              paperId: 'paper',
              api: _FormatApi(),
              generateOnly: true,
              initialResult: ApiResult.success(ReportFormats(items: formats)),
              metadataFactory: ({String? idempotencyKey}) =>
                  const ApiRequestMetadata(correlationId: 'formats'),
              onOpenReport: (_) {},
              onGenerateFormat: (_) {},
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      for (final version in supportedPipelineVersions) {
        expect(
          find.byKey(ValueKey('generate-format-$version')),
          formats.any((format) => format.pipelineVersion == version)
              ? findsNothing
              : findsOneWidget,
        );
        expect(find.byKey(ValueKey('report-format-$version')), findsNothing);
      }
      if (count == 5) {
        expect(
          find.text('All formats have already been generated.'),
          findsOneWidget,
        );
      }
      expect(tester.takeException(), isNull);
    });
  }
}

class _FormatApi implements ReportFormatsApi {
  /// Menyediakan satu format yang telah tersimpan untuk skenario pemilih.
  @override
  Future<ApiResult<ReportFormats>> listFormatsForPaper({
    required String paperId,
    required ApiRequestMetadata metadata,
  }) async => ApiResult<ReportFormats>.success(
    ReportFormats(
      items: <ReportFormatItem>[
        ReportFormatItem(
          reportId: '22222222-2222-2222-2222-222222222222',
          pipelineVersion: proseSummaryV1,
          formatLabel: 'Prose Summary',
          generatedAt: DateTime.utc(2026, 8, 27),
        ),
      ],
    ),
  );
}
