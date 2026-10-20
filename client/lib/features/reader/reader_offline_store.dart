// Menyimpan salinan report terakhir di perangkat agar Reader dapat dibuka offline.
// Penyimpanan memakai berkas aplikasi terpisah per akun dan report melalui path_provider.

import 'dart:convert';
import 'dart:io';

import 'package:path_provider/path_provider.dart';

import '../report_pipeline/report_pipeline_models.dart';

/// Menyediakan akses berkas sederhana untuk cache report offline.
abstract interface class ReaderCacheFileStore {
  /// Membaca isi berkas atau null bila tidak ada.
  Future<String?> read(String name);

  /// Menulis isi berkas secara durable.
  Future<void> write(String name, String content);

  /// Menghapus berkas bila ada.
  Future<void> delete(String name);
}

/// Menyimpan berkas cache pada direktori dukungan aplikasi melalui path_provider.
class PathProviderReaderCacheFileStore implements ReaderCacheFileStore {
  /// Memakai penyedia direktori yang diberikan atau direktori dukungan aplikasi.
  PathProviderReaderCacheFileStore({
    Future<Directory> Function()? directoryProvider,
  }) : _directoryProvider = directoryProvider ?? getApplicationSupportDirectory;

  final Future<Directory> Function() _directoryProvider;
  static const _folder = 'reader_cache';

  /// Menyusun berkas target dan memastikan direktori induknya tersedia.
  Future<File> _fileFor(String name) async {
    final root = await _directoryProvider();
    final directory = Directory('${root.path}/$_folder');
    if (!directory.existsSync()) {
      await directory.create(recursive: true);
    }
    return File('${directory.path}/$name');
  }

  @override
  Future<String?> read(String name) async {
    final file = await _fileFor(name);
    if (!file.existsSync()) return null;
    return file.readAsString();
  }

  @override
  Future<void> write(String name, String content) async {
    final file = await _fileFor(name);
    await file.parent.create(recursive: true);
    await file.writeAsString(content, flush: true);
  }

  @override
  Future<void> delete(String name) async {
    final file = await _fileFor(name);
    if (file.existsSync()) {
      await file.delete();
    }
  }
}

/// Menyimpan salinan artifact report yang cukup untuk dibangun ulang offline.
class CachedReaderReport {
  /// Membuat salinan dengan seluruh field artifact dan waktu simpan.
  const CachedReaderReport({
    required this.reportId,
    required this.paperId,
    required this.pipelineVersion,
    required this.markdownContent,
    this.formatLabel,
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
    markdownContent: artifact.markdownContent,
    formatLabel: artifact.formatLabel,
    htmlContent: artifact.htmlContent,
    renderedHtmlHash: artifact.renderedHtmlHash,
    signal: artifact.signal,
    rating: artifact.rating,
    generatedAt: artifact.generatedAt,
    savedAt: savedAt,
  );

  final String reportId;
  final String paperId;
  final String pipelineVersion;
  final String markdownContent;
  final String? formatLabel;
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
      formatLabel: decoded['format_label'] as String?,
      htmlContent: decoded['html_content'] as String?,
      renderedHtmlHash: decoded['rendered_html_hash'] as String?,
      signal: decoded['signal'] is Map
          ? Map<String, Object?>.from(decoded['signal'] as Map)
          : const <String, Object?>{},
      rating: rating is int ? rating : null,
      generatedAt: generatedAt,
      savedAt: savedAt,
    );
  }
}

/// Antarmuka cache report offline yang terpisah per akun.
abstract interface class ReaderCacheStore {
  /// Membaca salinan report milik akun atau null bila belum tersimpan.
  Future<CachedReaderReport?> read({
    required String accountId,
    required String reportId,
  });

  /// Menyimpan salinan report milik akun.
  Future<void> write({
    required String accountId,
    required String reportId,
    required CachedReaderReport report,
  });

  /// Menghapus salinan report milik akun.
  Future<void> delete({required String accountId, required String reportId});
}

/// Cache berbasis berkas dengan nama unik per akun dan report.
class FileReaderCacheStore implements ReaderCacheStore {
  /// Memakai penyimpanan berkas yang diberikan atau penyimpanan path_provider.
  FileReaderCacheStore({ReaderCacheFileStore? fileStore})
    : _fileStore = fileStore ?? PathProviderReaderCacheFileStore();

  final ReaderCacheFileStore _fileStore;
  static final _safeIdentifier = RegExp(r'^[A-Za-z0-9._-]{1,128}$');

  /// Menolak identifier tidak aman agar tidak keluar dari direktori cache.
  String? _fileName(String accountId, String reportId) {
    if (!_safeIdentifier.hasMatch(accountId)) return null;
    if (!_safeIdentifier.hasMatch(reportId)) return null;
    return '$accountId/$reportId.json';
  }

  @override
  Future<CachedReaderReport?> read({
    required String accountId,
    required String reportId,
  }) async {
    final name = _fileName(accountId, reportId);
    if (name == null) return null;
    final raw = await _fileStore.read(name);
    if (raw == null) return null;
    return CachedReaderReport.fromJson(raw);
  }

  @override
  Future<void> write({
    required String accountId,
    required String reportId,
    required CachedReaderReport report,
  }) async {
    final name = _fileName(accountId, reportId);
    if (name == null) return;
    await _fileStore.write(name, jsonEncode(report.toJson()));
  }

  @override
  Future<void> delete({
    required String accountId,
    required String reportId,
  }) async {
    final name = _fileName(accountId, reportId);
    if (name == null) return;
    await _fileStore.delete(name);
  }
}
