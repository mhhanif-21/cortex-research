/// Adapter dokumen generik ke konten Reader bersama tanpa renderer format khusus.
library;

import '../../core/api/json_codec.dart';
import '../../core/api/reader_asset_loader.dart';
import '../reader/reader_models.dart';

/// Mengubah bagian dinamis, bukti, tabel dan gambar ke representasi pembaca aman.
ReaderReport reportDocumentToReader(
  Map<String, Object?> document, {
  required String resourceId,
  required String formatName,
  String paperId = '',
  String? formatId,
  int? formatRevision,
  int? rating,
  String pipelineVersion = 'custom_format_v1',
  String? previewRoomId,
  Uri? assetBaseUri,
  ReaderAssetLoader? assetLoader,
}) {
  if (document['schema_version'] != 'report-document@1.0') {
    throw const FormatException('Unsupported report document');
  }
  final title = requireJsonString(document, 'title');
  final sections = document['sections'];
  if (sections is! List || sections.isEmpty) {
    throw const FormatException('Missing sections');
  }
  final markdown = <String>['# ${title.replaceAll('\n', ' ')}'];
  final figures = <ReaderFigure>[];
  final evidence = <ReaderEvidence>[];
  final sectionIds = <String>{};
  for (final rawSection in sections) {
    final section = requireJsonObject(rawSection);
    if (!sectionIds.add(requireJsonString(section, 'id'))) {
      throw const FormatException('Duplicate section');
    }
    markdown.add(
      '\n## ${requireJsonString(section, 'title').replaceAll('\n', ' ')}\n',
    );
    final blocks = section['blocks'];
    if (blocks is! List || blocks.isEmpty) {
      throw const FormatException('Missing blocks');
    }
    for (final rawBlock in blocks) {
      final block = requireJsonObject(rawBlock);
      switch (block['type']) {
        case 'paragraph':
          markdown.add(requireJsonString(block, 'text'));
          final items = block['evidence'] ?? const [];
          if (items is! List) throw const FormatException('Invalid evidence');
          for (final raw in items) {
            final item = requireJsonObject(raw);
            final quote = item['quote'];
            if (quote is String && quote.isNotEmpty) {
              evidence.add(
                ReaderEvidence(
                  id: 'evidence-${evidence.length + 1}',
                  sourceId: item['source_section_id'] as String? ?? '',
                  quote: quote,
                  relation: ReaderRelation.supports,
                ),
              );
            }
          }
        case 'table':
          final rows = block['rows'];
          if (rows is! List || rows.isEmpty) {
            throw const FormatException('Missing table rows');
          }
          final cells = rows.map((row) {
            if (row is! List || row.any((cell) => cell is! String)) {
              throw const FormatException('Invalid table cell');
            }
            return row
                .cast<String>()
                .map(
                  (cell) => cell.replaceAll('|', '\\|').replaceAll('\n', ' '),
                )
                .toList();
          }).toList();
          final caption = block['caption'];
          if (caption is String && caption.isNotEmpty) markdown.add(caption);
          markdown.add('| ${cells.first.join(' | ')} |');
          markdown.add(
            '| ${List.filled(cells.first.length, '---').join(' | ')} |',
          );
          for (final row in cells.skip(1)) {
            markdown.add('| ${row.join(' | ')} |');
          }
        case 'figure':
          final id = 'studio-figure-${figures.length + 1}';
          final path = requireJsonString(block, 'asset_path');
          figures.add(
            ReaderFigure(
              id: id,
              caption: block['caption'] as String? ?? '',
              assetPath: path,
            ),
          );
          markdown.add('<!-- cortex-visual:$id -->');
        default:
          throw const FormatException('Unsupported content block');
      }
      markdown.add('');
    }
  }
  final source = requireJsonString(document, 'source_identifier');
  return ReaderReport(
    id: resourceId,
    paperId: paperId,
    formatId: formatId,
    formatRevision: formatRevision,
    rating: rating,
    previewRoomId: previewRoomId,
    title: title,
    authors: '',
    formatLabel: formatName,
    markdown: markdown.join('\n'),
    sourceUri: 'https://arxiv.org/abs/${Uri.encodeComponent(source)}',
    pdfUri: 'https://arxiv.org/pdf/${Uri.encodeComponent(source)}',
    figures: List.unmodifiable(figures),
    evidence: List.unmodifiable(evidence),
    pipelineVersion: pipelineVersion,
    assetBaseUri: assetBaseUri,
    assetLoader: assetLoader,
  );
}
