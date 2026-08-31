// Purpose: provide the production Library read path from Core's paginated
// report summaries.
// Boundary: only committed public report fields are mapped; prompts, provider
// lineage, and internal signal payloads never enter the client model.

import '../../core/api/api_models.dart';
import '../report_pipeline/report_pipeline_api.dart';
import '../report_pipeline/report_pipeline_models.dart';
import 'library_models.dart';

typedef LibraryRequestMetadataFactory =
    ApiRequestMetadata Function({String? idempotencyKey});

class CoreLibraryRepository implements LibraryRepository {
  CoreLibraryRepository({
    required ReportLibraryApi api,
    required LibraryRequestMetadataFactory metadataFactory,
  }) : _api = api,
       _metadataFactory = metadataFactory;

  final ReportLibraryApi _api;
  final LibraryRequestMetadataFactory _metadataFactory;
  List<LibraryReport> _cache = const <LibraryReport>[];

  @override
  Future<List<LibraryReport>> loadCached() async => _cache;

  @override
  Future<LibraryRefreshResult> refresh() async {
    final result = await _api.listReports(metadata: _metadataFactory());
    if (!result.isSuccess || result.value == null) {
      if (_cache.isNotEmpty) {
        return LibraryRefreshResult.offline(reports: _cache);
      }
      return LibraryRefreshResult.failure(
        result.error?.message ?? 'Library belum dapat dimuat dari Core API.',
      );
    }
    final reports = result.value!.items
        .map(_toLibraryReport)
        .toList(growable: false);
    _cache = List<LibraryReport>.unmodifiable(reports);
    return LibraryRefreshResult.success(_cache);
  }

  @override
  Future<RatingOutcome> rateReport({
    required String reportId,
    required int rating,
  }) async {
    final result = await _api.rateReport(
      reportId: reportId,
      rating: rating,
      metadata: _metadataFactory(),
    );
    if (result.isSuccess) return RatingOutcome.saved();
    return result.error?.statusCode == 409
        ? RatingOutcome.conflict()
        : RatingOutcome.failed();
  }

  @override
  Future<LibraryDeleteOutcome> deleteReport({required String reportId}) async {
    final result = await _api.deleteReport(
      reportId: reportId,
      metadata: _metadataFactory(),
    );
    if (result.isSuccess) {
      _cache = _cache.where((report) => report.id != reportId).toList(
        growable: false,
      );
      return LibraryDeleteOutcome.deleted();
    }
    return result.error?.statusCode == 409
        ? LibraryDeleteOutcome.conflict()
        : LibraryDeleteOutcome.failed();
  }

  static LibraryReport _toLibraryReport(ReportLibraryItem item) {
    return LibraryReport(
      id: item.reportId,
      title: item.title ?? _titleFromMarkdown(item.markdownContent),
      authors: item.authors.join(', '),
      summary: _summaryFromMarkdown(item.markdownContent),
      category: item.categories.isEmpty ? '' : item.categories.first,
      relevanceTags: item.relevanceTags.toSet(),
      contributionType: item.contributionTypes.isEmpty
          ? ''
          : item.contributionTypes.first,
      publishedAtUtc: item.generatedAt,
      rating: item.rating,
    );
  }

  static String _titleFromMarkdown(String markdown) {
    for (final line in markdown.split('\n')) {
      final trimmed = line.trim();
      if (trimmed.startsWith('# ')) {
        final title = trimmed.substring(2).trim();
        if (title.isNotEmpty) return title;
      }
    }
    return '';
  }

  static String _summaryFromMarkdown(String markdown) {
    var passedTitle = false;
    for (final line in markdown.split('\n')) {
      final trimmed = line.trim();
      if (trimmed.isEmpty) continue;
      if (trimmed.startsWith('#')) {
        passedTitle = true;
        continue;
      }
      if (!passedTitle) continue;
      final summary = trimmed.replaceFirst(RegExp(r'^[-*] '), '').trim();
      if (summary.isEmpty) continue;
      return summary.length > 240 ? '${summary.substring(0, 240)}…' : summary;
    }
    return '';
  }
}
