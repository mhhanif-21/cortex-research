import '../../core/api/api_models.dart';
import '../../core/api/core_api_client.dart';
import '../../core/api/request_ids.dart';
import 'explore_models.dart';

typedef ExploreMetadataFactory = ApiRequestMetadata Function({
  String? idempotencyKey,
});

class CoreExploreRepository {
  CoreExploreRepository({
    required CoreApiClient client,
    required ExploreMetadataFactory metadataFactory,
  }) : _client = client,
       _metadataFactory = metadataFactory;

  final CoreApiClient _client;
  final ExploreMetadataFactory _metadataFactory;

  Future<ExploreSearchResult> search({
    required String categoryKey,
    required int maxResults,
  }) async {
    final meta = _metadataFactory();
    final result = await _client.send<Object?>(
      ApiCommand<Object?>(
        path: '/v1/custom-search',
        metadata: meta,
        body: <String, Object?>{
          'category_key': categoryKey,
          'max_results': maxResults,
        },
      ),
    );
    if (!result.isSuccess) {
      throw ExploreRepositoryError(
        result.error?.message ?? 'Gagal mencari paper.',
      );
    }
    final data = _toMap(result.value);
    final rawCandidates = (data['candidates'] as List?) ?? const <Object?>[];
    return ExploreSearchResult(
      sessionId: data['session_id'] as String,
      categoryKey: data['category_key'] as String,
      categoryName: data['category_name'] as String,
      candidates: rawCandidates
          .map((item) {
            final c = _toMap(item);
            return ExploreCandidate(
              candidateId: c['candidate_id'] as String,
              arxivId: c['arxiv_id'] as String,
              revision: c['revision'] as String,
              title: c['title'] as String,
              authors: ((c['authors'] as List?) ?? const <Object?>[])
                  .cast<String>(),
              abstractEn: c['abstract_en'] as String,
              abstractId: c['abstract_id'] as String?,
              publishedAt: DateTime.parse(c['published_at'] as String),
              sourceUrl: c['source_url'] as String,
              searchRank: c['search_rank'] as int,
            );
          })
          .toList(growable: false),
      totalFound: (data['total_found'] as int?) ?? 0,
      totalExcluded: (data['total_excluded'] as int?) ?? 0,
      totalNoHtml: (data['total_no_html'] as int?) ?? 0,
    );
  }

  Future<ExploreGenerateResult> generate({
    required String sessionId,
    required List<String> candidateIds,
    required String pipelineVersion,
  }) async {
    final key = newIdempotencyKey('custom-search');
    final meta = _metadataFactory(idempotencyKey: key).copyWith(
      idempotencyHeaderName: 'X-Idempotency-Key',
    );
    final result = await _client.send<Object?>(
      ApiCommand<Object?>(
        path: '/v1/custom-search/$sessionId/generate',
        metadata: meta,
        body: <String, Object?>{
          'selected_candidate_ids': candidateIds,
          'pipeline_version': pipelineVersion,
        },
      ),
    );
    if (!result.isSuccess) {
      throw ExploreRepositoryError(
        result.error?.message ?? 'Gagal membuat laporan.',
      );
    }
    final data = _toMap(result.value);
    final rawPapers = (data['generated_papers'] as List?) ?? const <Object?>[];
    final generatedPapers = rawPapers.map((item) {
      final p = _toMap(item);
      return GeneratedPaperItem(
        paperId: p['paper_id'] as String,
        jobId: p['job_id'] as String,
        title: (p['title'] as String?) ?? '',
      );
    }).toList(growable: false);

    return ExploreGenerateResult(
      generatedCount: (data['generated_count'] as int?) ?? 0,
      skippedCount: (data['skipped_count'] as int?) ?? 0,
      generatedPapers: generatedPapers,
    );
  }

  static Map<String, Object?> _toMap(Object? value) {
    if (value is Map<String, Object?>) return value;
    if (value is Map) {
      return value.map((k, v) => MapEntry(k.toString(), v));
    }
    throw const FormatException('Expected JSON object');
  }
}

class ExploreRepositoryError implements Exception {
  ExploreRepositoryError(this.message);
  final String message;

  @override
  String toString() => message;
}
