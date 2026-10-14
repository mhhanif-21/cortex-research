// Purpose: menyediakan jalur baca Library produksi dari ringkasan laporan Core berpaginasi dengan filter sisi server dan halaman berbasis kursor.
// Hanya field laporan publik yang telah dikomit yang dipetakan; prompt, lineage penyedia, dan muatan sinyal internal tidak pernah masuk model klien.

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

  /// Memuat facet lengkap agar opsi tidak terbatas pada halaman aktif.
  @override
  Future<LibraryFacets?> loadFacets() async {
    final result = await _api.listFacets(metadata: _metadataFactory());
    if (!result.isSuccess || result.value == null) return null;
    return LibraryFacets(
      categories: result.value!.categories,
      formats: result.value!.formats
          .map(
            (format) => LibraryFormatOption(
              pipelineVersion: format.pipelineVersion,
              label: format.formatLabel,
            ),
          )
          .toList(growable: false),
    );
  }

  @override
  Future<LibraryPageResult> fetchPage({
    String? cursor,
    LibraryFilters filters = const LibraryFilters(),
  }) async {
    final result = await _api.listReports(
      metadata: _metadataFactory(),
      cursor: cursor,
      query: _queryFor(filters),
    );
    if (!result.isSuccess || result.value == null) {
      final message =
          result.error?.message ?? 'Library could not be loaded from Core API.';
      if (cursor != null) return LibraryPageResult.failure(message);
      if (_cache.isNotEmpty) return LibraryPageResult.offline(reports: _cache);
      return LibraryPageResult.failure(message);
    }
    final page = result.value!;
    final reports = page.items.map(_toLibraryReport).toList(growable: false);
    _cache = cursor == null
        ? List<LibraryReport>.unmodifiable(reports)
        : List<LibraryReport>.unmodifiable(<LibraryReport>[
            ..._cache,
            ...reports,
          ]);
    return LibraryPageResult.success(reports, nextCursor: page.nextCursor);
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
      _cache = _cache
          .where((report) => report.id != reportId)
          .toList(growable: false);
      return LibraryDeleteOutcome.deleted();
    }
    return result.error?.statusCode == 409
        ? LibraryDeleteOutcome.conflict()
        : LibraryDeleteOutcome.failed();
  }

  static ReportLibraryQuery _queryFor(LibraryFilters filters) {
    final keyword = filters.keyword.trim();
    return ReportLibraryQuery(
      keyword: keyword.isEmpty ? null : keyword,
      category: filters.category,
      pipelineVersion: filters.pipelineVersion,
    );
  }

  static LibraryReport _toLibraryReport(ReportLibraryItem item) {
    return LibraryReport(
      id: item.reportId,
      paperId: item.paperId,
      pipelineVersion: item.pipelineVersion ?? '',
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
