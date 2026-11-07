/// Dekode katalog yang mempertahankan pilihan valid saat satu item tidak didukung.
library;

import '../../core/api/json_codec.dart';
import 'report_format_reference.dart';

/// Menghasilkan daftar immutable tanpa menggandakan identitas format.
List<ReportFormatOption> decodeReportFormatCatalog(Object? payload) {
  final json = requireJsonObject(payload);
  final items = json['items'];
  if (items is! List) throw const FormatException('Expected catalog items');
  final formats = <ReportFormatOption>[];
  final identities = <FormatIdentity>{};
  for (final item in items) {
    try {
      final option = ReportFormatOption.fromJson(requireJsonObject(item));
      if (identities.add(option.reference.identity)) formats.add(option);
    } on FormatException {
      // Entri versi mendatang tidak membatalkan seluruh katalog yang masih valid.
      continue;
    }
  }
  return List.unmodifiable(formats);
}
