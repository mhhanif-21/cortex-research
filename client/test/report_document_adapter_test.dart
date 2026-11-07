/// Memverifikasi satu renderer menerima paragraf, tabel, gambar dan bukti generik.
library;

import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/features/report_formats/report_document_adapter.dart';

void main() {
  test('document preserves content and scoped visual markers', () {
    final report = reportDocumentToReader(
      {
        'schema_version': 'report-document@1.0',
        'title': 'A paper',
        'source_identifier': '2401.00001v1',
        'sections': [
          {
            'id': 'problem',
            'title': 'Problem',
            'blocks': [
              {
                'type': 'paragraph',
                'text': '**Problem:** sparse observations.',
                'evidence': [
                  {'source_section_id': 'S1', 'quote': 'Original source quote'},
                ],
              },
              {
                'type': 'table',
                'caption': 'Measured results',
                'rows': [
                  ['Method', 'Score'],
                  ['A', '1.5'],
                ],
              },
              {
                'type': 'figure',
                'caption': 'Original figure',
                'asset_path':
                    '/v1/format-studio/rooms/19a0059d-7429-404f-8b0f-96e015f10e92/assets/9cf8ccea-9f36-4a71-b663-8dea6c280d3f',
              },
            ],
          },
        ],
      },
      resourceId: 'preview-run',
      formatName: 'Problem and solution',
      previewRoomId: 'room',
    );
    expect(report.markdown, contains('**Problem:** sparse observations.'));
    expect(report.markdown, contains('| A | 1.5 |'));
    expect(report.markdown, contains('<!-- cortex-visual:studio-figure-1 -->'));
    expect(report.figures.single.caption, 'Original figure');
    expect(report.evidence.single.sourceId, 'S1');
    expect(report.previewRoomId, 'room');
  });
  test(
    'unsupported schema is rejected instead of producing an empty report',
    () {
      expect(
        () => reportDocumentToReader(
          {'schema_version': 'future'},
          resourceId: 'run',
          formatName: 'Format',
        ),
        throwsFormatException,
      );
    },
  );
}
