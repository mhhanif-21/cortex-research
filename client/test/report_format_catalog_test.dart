/// Memverifikasi katalog dinamis tetap membedakan format pada engine yang sama.
library;

import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/features/report_formats/report_format_catalog.dart';

void main() {
  test(
    'distinct custom IDs survive malformed unknown and duplicate entries',
    () {
      final first = {
        'kind': 'custom',
        'pipeline_version': 'custom_format_v1',
        'format_id': '19a0059d-7429-404f-8b0f-96e015f10e92',
        'format_key': '19a0059d-7429-404f-8b0f-96e015f10e92',
        'name': 'Problem and solution',
        'revision': 5,
      };
      final second = {
        ...first,
        'format_id': 'f2cef60a-c868-4256-bad6-ef2547abc896',
        'format_key': 'f2cef60a-c868-4256-bad6-ef2547abc896',
      };
      final formats = decodeReportFormatCatalog({
        'items': [
          first,
          null,
          {'kind': 'future'},
          first,
          second,
        ],
      });
      expect(formats, hasLength(2));
      expect(
        formats.first.reference.identity,
        isNot(formats.last.reference.identity),
      );
      expect(formats.first.name, 'Problem and solution');
    },
  );
  test('invalid catalog envelope fails instead of fabricating options', () {
    expect(() => decodeReportFormatCatalog({}), throwsFormatException);
  });
}
