// Menyimpan payload laporan offline tanpa kredensial atau metadata permintaan.

import 'dart:convert';

import '../report_pipeline/report_pipeline_models.dart';
import '../../core/api/json_codec.dart';

/// Menyimpan salinan artifact report yang cukup untuk dibangun ulang offline.
class CachedReaderReport {
  /// Membuat salinan dengan seluruh field artifact dan waktu simpan.
  const CachedReaderReport({
    required this.reportId,
    required this.paperId,
    required this.pipelineVersion,
    required this.markdownContent,
    this.formatLabel,
    this.formatId,
    this.formatRevision,
    this.document,
    this.htmlContent,
    this.renderedHtmlHash,
    this.signal = const <String, Object?>{},
    this.rating,
    required this.generatedAt,
    required this.savedAt,
  });

  /// Menyusun salinan dari artifact report nyata.
  factory CachedReaderReport.fromArtifact({
    required ReportArtifactRead artifact,
    required DateTime savedAt,
  }) => CachedReaderReport(
    reportId: artifact.reportId,
    paperId: artifact.paperId,
    pipelineVersion: artifact.pipelineVersion,
    markdownContent: _withoutSignedLinks(artifact.markdownContent),
    formatLabel: artifact.formatLabel,
    formatId: artifact.formatId,
    formatRevision: artifact.formatRevision,
    document: artifact.document == null
        ? null
        : requireJsonObject(
            jsonDecode(_withoutSignedLinks(jsonEncode(artifact.document))),
          ),
    htmlContent: artifact.htmlContent == null
        ? null
        : _withoutSignedLinks(artifact.htmlContent!),
    renderedHtmlHash: artifact.renderedHtmlHash,
    signal: <String, Object?>{
      for (final key in const [
        'category',
        'subcategory',
        'abstract_only',
        'full_text_unavailable',
      ])
        if (artifact.signal[key] is String || artifact.signal[key] is bool)
          key: artifact.signal[key],
    },
    rating: artifact.rating,
    generatedAt: artifact.generatedAt,
    savedAt: savedAt,
  );

  final String reportId;
  final String paperId;
  final String pipelineVersion;
  final String markdownContent;
  final String? formatLabel;
  final String? formatId;
  final int? formatRevision;
  final Map<String, Object?>? document;
  final String? htmlContent;
  final String? renderedHtmlHash;
  final Map<String, Object?> signal;
  final int? rating;
  final DateTime generatedAt;
  final DateTime savedAt;

  /// Membangun ulang artifact report dari salinan tersimpan.
  ReportArtifactRead toArtifact() => ReportArtifactRead(
    reportId: reportId,
    paperId: paperId,
    pipelineVersion: pipelineVersion,
    markdownContent: markdownContent,
    formatLabel: formatLabel,
    formatId: formatId,
    formatRevision: formatRevision,
    document: document,
    htmlContent: htmlContent,
    renderedHtmlHash: renderedHtmlHash,
    signal: signal,
    rating: rating,
    generatedAt: generatedAt,
  );

  /// Mengubah salinan menjadi peta JSON yang dapat disimpan.
  Map<String, Object?> toJson() => <String, Object?>{
    'report_id': reportId,
    'paper_id': paperId,
    'pipeline_version': pipelineVersion,
    'markdown_content': markdownContent,
    'format_label': formatLabel,
    'format_id': formatId,
    'format_revision': formatRevision,
    'document': document,
    'html_content': htmlContent,
    'rendered_html_hash': renderedHtmlHash,
    'signal': signal,
    'rating': rating,
    'generated_at': generatedAt.toIso8601String(),
    'saved_at': savedAt.toIso8601String(),
  };

  /// Membaca salinan dari JSON; mengembalikan null bila data tidak lengkap.
  static CachedReaderReport? fromJson(String raw) {
    final Object? decoded;
    try {
      decoded = jsonDecode(raw);
    } on FormatException {
      return null;
    }
    if (decoded is! Map) return null;
    final reportId = decoded['report_id'];
    final paperId = decoded['paper_id'];
    final pipelineVersion = decoded['pipeline_version'];
    final markdown = decoded['markdown_content'];
    final generatedAt = DateTime.tryParse('${decoded['generated_at']}');
    final savedAt = DateTime.tryParse('${decoded['saved_at']}');
    if (reportId is! String ||
        paperId is! String ||
        pipelineVersion is! String ||
        markdown is! String ||
        generatedAt == null ||
        savedAt == null) {
      return null;
    }
    final rating = decoded['rating'];
    return CachedReaderReport(
      reportId: reportId,
      paperId: paperId,
      pipelineVersion: pipelineVersion,
      markdownContent: markdown,
      formatId: decoded['format_id'] is String
          ? decoded['format_id'] as String
          : null,
      formatRevision: decoded['format_revision'] is int
          ? decoded['format_revision'] as int
          : null,
      document: decoded['document'] is Map
          ? Map<String, Object?>.from(decoded['document'] as Map)
          : null,
      formatLabel: decoded['format_label'] is String
          ? decoded['format_label'] as String
          : null,
      htmlContent: decoded['html_content'] is String
          ? decoded['html_content'] as String
          : null,
      renderedHtmlHash: decoded['rendered_html_hash'] is String
          ? decoded['rendered_html_hash'] as String
          : null,
      signal: decoded['signal'] is Map
          ? Map<String, Object?>.from(decoded['signal'] as Map)
          : const <String, Object?>{},
      rating: rating is int ? rating : null,
      generatedAt: generatedAt,
      savedAt: savedAt,
    );
  }
}

/// Membuang parameter otorisasi temporer dari tautan yang masuk payload cache.
String _withoutSignedLinks(String value) =>
    value.replaceAllMapped(RegExp(r'''https?://[^\s<>"']+'''), (match) {
      final uri = Uri.tryParse(match.group(0)!);
      if (uri == null) return '';
      final sensitive = uri.queryParameters.keys.any(
        (key) =>
            const {
              'token',
              'access_token',
              'signature',
              'sig',
              'expires',
              'se',
            }.contains(key.toLowerCase()) ||
            key.toLowerCase().startsWith('x-amz-') ||
            key.toLowerCase().startsWith('x-goog-'),
      );
      return sensitive
          ? uri.replace(query: '', fragment: '').toString()
          : match.group(0)!;
    });
