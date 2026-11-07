// Purpose: mengubah dokumen v2 server-rendered terbatas menjadi data pembaca native yang aman.
// Klien tidak pernah memasang HTML laporan arbitrer di WebView.

import '../../core/api/reader_asset_loader.dart';

import '../../core/api/request_ids.dart';
import '../report_pipeline/report_pipeline_models.dart';
import 'reader_models.dart';
import '../report_formats/report_document_adapter.dart';

class V2ReportPresentation {
  const V2ReportPresentation._();

  static ReaderReport fromArtifact({
    required ReportArtifactRead artifact,
    Uri? assetBaseUri,
    ReaderAssetLoader? assetLoader,
  }) {
    if (artifact.document != null) {
      return reportDocumentToReader(
        artifact.document!,
        resourceId: artifact.reportId,
        paperId: artifact.paperId,
        formatId: artifact.formatId,
        formatRevision: artifact.formatRevision,
        rating: artifact.rating,
        pipelineVersion: artifact.pipelineVersion,
        formatName: artifact.formatLabel ?? 'Custom format',
        assetBaseUri: assetBaseUri,
        assetLoader: assetLoader,
      );
    }
    final title = _titleFromMarkdown(artifact.markdownContent);
    final figures = _figuresFromHtml(
      artifact.htmlContent ?? '',
      reportId: artifact.reportId,
    );
    return ReaderReport(
      id: artifact.reportId,
      paperId: artifact.paperId,
      formatId: artifact.formatId,
      formatRevision: artifact.formatRevision,
      title: title,
      // Penulis belum ada di kontrak report; jangan memakai label format.
      authors: '',
      formatLabel:
          artifact.formatLabel ??
          reportFormatLabels[artifact.pipelineVersion] ??
          artifact.pipelineVersion,
      markdown: artifact.markdownContent,
      sourceUri: '',
      pdfUri: '',
      figures: figures,
      rating: artifact.rating,
      pipelineVersion: artifact.pipelineVersion,
      htmlContent: artifact.htmlContent,
      renderedHtmlHash: artifact.renderedHtmlHash,
      signal: artifact.signal,
      assetBaseUri: assetBaseUri,
      assetLoader: assetLoader,
      offlineMathAvailable: (artifact.htmlContent ?? '').contains(
        'data-katex-runtime="offline-static-v1"',
      ),
    );
  }

  static final RegExp _heading = RegExp(r'^#\s+(.+)$', multiLine: true);
  static final RegExp _figure = RegExp(
    r'<figure\b[^>]*\bdata-visual-id="([A-Za-z0-9._:-]+)"[^>]*>([\s\S]*?)</figure>',
    caseSensitive: false,
  );
  static final RegExp _caption = RegExp(
    r'<figcaption>([\s\S]*?)</figcaption>',
    caseSensitive: false,
  );
  static final RegExp _image = RegExp(
    r'<img\b[^>]*\bsrc="([^"]+)"[^>]*>',
    caseSensitive: false,
  );
  static final RegExp _row = RegExp(
    r'<tr>([\s\S]*?)</tr>',
    caseSensitive: false,
  );
  static final RegExp _cell = RegExp(
    r'<t[hd]>([\s\S]*?)</t[hd]>',
    caseSensitive: false,
  );
  static final RegExp _tag = RegExp(r'<[^>]*>');

  static String _titleFromMarkdown(String markdown) {
    final title = _heading.firstMatch(markdown)?.group(1)?.trim();
    return title == null || title.isEmpty ? 'Report research' : title;
  }

  static List<ReaderFigure> _figuresFromHtml(
    String html, {
    required String reportId,
  }) {
    final figures = <ReaderFigure>[];
    for (final match in _figure.allMatches(html)) {
      final body = match.group(2) ?? '';
      final caption = _plainText(_caption.firstMatch(body)?.group(1) ?? '');
      final imagePath = _image.firstMatch(body)?.group(1);
      final rows = _tableRows(body);
      final assetPath =
          imagePath != null &&
              _isApprovedAssetPath(imagePath, reportId: reportId)
          ? imagePath
          : null;
      figures.add(
        ReaderFigure(
          id: match.group(1)!,
          caption: caption.isEmpty ? 'Visual sumber' : caption,
          available: assetPath != null || rows.isNotEmpty,
          assetPath: assetPath,
          tableRows: rows,
        ),
      );
    }
    return List<ReaderFigure>.unmodifiable(figures);
  }

  static List<List<String>> _tableRows(String body) {
    final rows = <List<String>>[];
    for (final row in _row.allMatches(body)) {
      final cells = _cell
          .allMatches(row.group(1) ?? '')
          .map((cell) => _plainText(cell.group(1) ?? ''))
          .toList(growable: false);
      if (cells.isNotEmpty) rows.add(cells);
    }
    return List<List<String>>.unmodifiable(rows);
  }

  static bool _isApprovedAssetPath(String value, {required String reportId}) =>
      RegExp(
        '^/v1/reports/${RegExp.escape(reportId)}/assets/$uuidPattern\$',
      ).hasMatch(value) &&
      !value.contains('..') &&
      !value.contains('\\');

  static String _plainText(String value) => value
      .replaceAll(_tag, '')
      .replaceAll('&amp;', '&')
      .replaceAll('&lt;', '<')
      .replaceAll('&gt;', '>')
      .replaceAll('&quot;', '"')
      .replaceAll('&#x27;', "'")
      .trim();
}
