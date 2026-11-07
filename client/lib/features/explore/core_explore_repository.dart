import '../../core/api/api_models.dart';
import '../../core/api/core_api_client.dart';
import '../../core/api/json_codec.dart';
import '../../core/api/request_ids.dart';
import 'explore_models.dart';
import '../report_formats/report_format_reference.dart';

typedef ExploreMetadataFactory =
    ApiRequestMetadata Function({String? idempotencyKey});

class CoreExploreRepository {
  CoreExploreRepository({
    required CoreApiClient client,
    required ExploreMetadataFactory metadataFactory,
    this.exampleRoomId,
  }) : _client = client,
       _metadataFactory = metadataFactory;

  final String? exampleRoomId;
  int _searchSequence = 0;
  final CoreApiClient _client;
  final ExploreMetadataFactory _metadataFactory;
  final Map<String, String> _generationKeys = {};

  // Holding area disimpan per repositori agar bertahan saat layar dibangun ulang.
  ExploreSearchResult? _holdingArea;
  final Set<String> _holdingSelection = <String>{};

  /// Hasil pencarian aktif dari sesi backend yang belum dikonsumsi generate.
  ExploreSearchResult? get holdingArea => _holdingArea;

  /// Kandidat terpilih pada holding area aktif.
  Set<String> get holdingSelection =>
      Set<String>.unmodifiable(_holdingSelection);

  /// Menyelaraskan pilihan lokal dengan holding area sesi backend.
  void syncHoldingSelection(Set<String> candidateIds) {
    _holdingSelection
      ..clear()
      ..addAll(candidateIds);
  }

  /// Menghapus holding area setelah sesi backend selesai dipakai.
  void clearHoldingArea() {
    _holdingArea = null;
    _holdingSelection.clear();
    _generationKeys.clear();
  }

  /// Memuat katalog kategori dua tingkat dari endpoint pengaturan katalog.
  Future<ExploreCatalog> loadCatalog() async {
    final result = await _client.fetch<Object?>(
      ApiQuery<Object?>(
        path: '/v1/settings/categories/catalog',
        metadata: _metadataFactory(),
      ),
    );
    if (!result.isSuccess) {
      throw ExploreRepositoryError(
        result.error?.message ?? 'Category catalog failed to load.',
      );
    }
    final data = requireJsonObject(result.value);
    final rawGroups = (data['groups'] as List?) ?? const <Object?>[];
    final groups = rawGroups
        .map((item) {
          final group = requireJsonObject(item);
          final rawSubcategories =
              (group['subcategories'] as List?) ?? const <Object?>[];
          return ExploreCatalogGroup(
            key: requireJsonString(group, 'key'),
            label: requireJsonString(group, 'name'),
            subcategories: rawSubcategories
                .map((subItem) {
                  final subcategory = requireJsonObject(subItem);
                  return ExploreCatalogSubcategory(
                    key: requireJsonString(subcategory, 'key'),
                    label: requireJsonString(subcategory, 'name'),
                    arxivCategory: requireJsonString(
                      subcategory,
                      'arxiv_category',
                    ),
                  );
                })
                .toList(growable: false),
          );
        })
        .toList(growable: false);
    return ExploreCatalog(
      source: requireJsonString(data, 'source'),
      groups: groups,
    );
  }

  Future<ExploreSearchResult> search({
    required String categoryKey,
    required int maxResults,
  }) async {
    final sequence = ++_searchSequence;
    final meta = _metadataFactory();
    final result = await _client.send<Object?>(
      ApiCommand<Object?>(
        path: exampleRoomId == null
            ? '/v1/custom-search'
            : '/v1/format-studio/rooms/$exampleRoomId/example-search',
        metadata: meta,
        body: <String, Object?>{
          'category_key': categoryKey,
          'max_results': maxResults,
        },
      ),
    );
    if (!result.isSuccess) {
      throw ExploreRepositoryError(
        result.error?.message ?? 'Paper search failed.',
      );
    }
    final data = requireJsonObject(result.value);
    final rawCandidates = (data['candidates'] as List?) ?? const <Object?>[];
    final searchResult = ExploreSearchResult(
      sessionId: data['session_id'] as String,
      categoryKey: data['category_key'] as String,
      categoryName: data['category_name'] as String,
      candidates: rawCandidates
          .map((item) {
            final c = requireJsonObject(item);
            return ExploreCandidate(
              candidateId: c['candidate_id'] as String,
              arxivId: c['arxiv_id'] as String,
              revision: c['revision'] as String,
              title: c['title'] as String,
              authors: ((c['authors'] as List?) ?? const <Object?>[])
                  .cast<String>(),
              abstractEn: c['abstract_en'] as String,
              abstractId: c['abstract_id'] as String?,
              publishedAt: requireJsonDateTimeUtc(c, 'published_at'),
              sourceUrl: c['source_url'] as String,
              searchRank: c['search_rank'] as int,
            );
          })
          .toList(growable: false),
      totalFound: (data['total_found'] as int?) ?? 0,
      totalExcluded: (data['total_excluded'] as int?) ?? 0,
      totalNoHtml: (data['total_no_html'] as int?) ?? 0,
    );
    if (sequence == _searchSequence) {
      _holdingArea = searchResult;
      _holdingSelection.clear();
    }
    return searchResult;
  }

  Future<ExploreGenerateResult> generate({
    required String sessionId,
    required List<String> candidateIds,
    required String? pipelineVersion,
    ResolvedFormatReference? formatReference,
  }) async {
    final ids = candidateIds.toList()..sort();
    final requestKey =
        '$sessionId|${formatReference?.identity.key ?? pipelineVersion ?? 'default'}|${formatReference?.revision}|${ids.join(',')}';
    final key = _generationKeys.putIfAbsent(
      requestKey,
      () => newIdempotencyKey('custom-search'),
    );
    final meta = _metadataFactory(
      idempotencyKey: key,
    ).copyWith(idempotencyHeaderName: 'X-Idempotency-Key');
    final result = await _client.send<Object?>(
      ApiCommand<Object?>(
        path: '/v1/custom-search/$sessionId/generate',
        metadata: meta,
        body: <String, Object?>{
          'selected_candidate_ids': ids,
          if (formatReference != null)
            ...formatReference.toSubmissionFields()
          else if (pipelineVersion != null)
            'pipeline_version': pipelineVersion,
        },
      ),
    );
    if (!result.isSuccess) {
      throw ExploreRepositoryError(
        result.error?.statusCode == 429
            ? 'Report generation is temporarily limited. Your selection has not been submitted. Try again later.'
            : result.error?.message ?? 'Report generation failed.',
      );
    }
    final data = requireJsonObject(result.value);
    final rawPapers = (data['generated_papers'] as List?) ?? const <Object?>[];
    final generatedPapers = rawPapers
        .map((item) {
          final p = requireJsonObject(item);
          return GeneratedPaperItem(
            paperId: p['paper_id'] as String,
            jobId: p['job_id'] as String,
            title: (p['title'] as String?) ?? '',
          );
        })
        .toList(growable: false);

    final generatedCount = data['generated_count'];
    if (generatedCount is! int ||
        generatedCount != generatedPapers.length ||
        generatedPapers.any(
          (paper) => paper.paperId.isEmpty || paper.jobId.isEmpty,
        )) {
      throw ExploreRepositoryError(
        'The server did not confirm report tracking. Your selection is preserved.',
      );
    }
    _generationKeys.remove(requestKey);
    clearHoldingArea();
    return ExploreGenerateResult(
      generatedCount: generatedCount,
      skippedCount: (data['skipped_count'] as int?) ?? 0,
      generatedPapers: generatedPapers,
    );
  }
}

class ExploreRepositoryError implements Exception {
  ExploreRepositoryError(this.message);
  final String message;

  @override
  String toString() => message;
}
