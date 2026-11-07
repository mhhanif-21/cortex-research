/// Memverifikasi identitas pilihan format dan penguncian revisi pekerjaan.
library;

import 'package:flutter_test/flutter_test.dart';
import 'package:cortex_research_client/features/report_formats/report_format_reference.dart';

void main() {
  test('default identity remains stable across pinned revisions', () {
    final identity = FormatIdentity(
      key: '19a0059d-7429-404f-8b0f-96e015f10e92',
      isCustom: true,
    );
    final first = ResolvedFormatReference(identity: identity, revision: 1);
    final next = ResolvedFormatReference(identity: identity, revision: 7);
    expect(first.identity, next.identity);
    expect(first.toGenerationFields(), {
      'format_id': identity.key,
      'revision': 1,
    });
    expect(next.toGenerationFields()['revision'], 7);
  });
  test(
    'builtin generation remains compatible and malformed identity fails',
    () {
      final builtin = FormatIdentity(key: 'prose_summary_v1', isCustom: false);
      expect(
        ResolvedFormatReference(
          identity: builtin,
          revision: 1,
        ).toGenerationFields(),
        {'pipeline_version': 'prose_summary_v1'},
      );
      expect(
        () => FormatIdentity(key: 'bad', isCustom: true),
        throwsFormatException,
      );
      expect(
        () => FormatIdentity(key: 'custom_format_v1', isCustom: false),
        throwsFormatException,
      );
      expect(
        () => ResolvedFormatReference(identity: builtin, revision: 0),
        throwsFormatException,
      );
    },
  );
}
