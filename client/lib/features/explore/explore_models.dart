// Purpose: model data untuk fitur pencarian paper kustom sesuai permintaan.

/// Satu subkategori pada katalog kategori dari server.
class ExploreCatalogSubcategory {
  const ExploreCatalogSubcategory({
    required this.key,
    required this.label,
    required this.arxivCategory,
  });

  final String key;
  final String label;
  final String arxivCategory;
}

/// Satu grup kategori induk beserta subkategorinya.
class ExploreCatalogGroup {
  const ExploreCatalogGroup({
    required this.key,
    required this.label,
    required this.subcategories,
  });

  final String key;
  final String label;
  final List<ExploreCatalogSubcategory> subcategories;
}

/// Katalog dua tingkat yang dimuat dari endpoint katalog kategori.
class ExploreCatalog {
  const ExploreCatalog({required this.source, required this.groups});

  final String source;
  final List<ExploreCatalogGroup> groups;

  /// Seluruh subkategori dari semua grup sesuai urutan server.
  List<ExploreCatalogSubcategory> get subcategories =>
      <ExploreCatalogSubcategory>[
        for (final group in groups) ...group.subcategories,
      ];

  /// Mencari grup katalog berdasarkan kuncinya.
  ExploreCatalogGroup? groupByKey(String key) {
    for (final group in groups) {
      if (group.key == key) return group;
    }
    return null;
  }

  /// Mencari subkategori katalog berdasarkan kuncinya.
  ExploreCatalogSubcategory? subcategoryByKey(String key) {
    for (final group in groups) {
      for (final subcategory in group.subcategories) {
        if (subcategory.key == key) return subcategory;
      }
    }
    return null;
  }

  /// Mencari grup induk dari subkategori dengan kunci tertentu.
  ExploreCatalogGroup? groupOfSubcategory(String key) {
    for (final group in groups) {
      if (group.subcategories.any((subcategory) => subcategory.key == key)) {
        return group;
      }
    }
    return null;
  }
}

/// Menandai tahap pemuatan katalog kategori pada layar Explore.
enum ExploreCatalogLoadState { idle, loading, loaded, empty, error }

class ExploreCandidate {
  const ExploreCandidate({
    required this.candidateId,
    required this.arxivId,
    required this.revision,
    required this.title,
    required this.authors,
    required this.abstractEn,
    this.abstractId,
    required this.publishedAt,
    required this.sourceUrl,
    required this.searchRank,
  });
  final String candidateId;
  final String arxivId;
  final String revision;
  final String title;
  final List<String> authors;
  final String abstractEn;
  final String? abstractId;
  final DateTime publishedAt;
  final String sourceUrl;
  final int searchRank;
}

class ExploreSearchResult {
  const ExploreSearchResult({
    required this.sessionId,
    required this.categoryKey,
    required this.categoryName,
    required this.candidates,
    required this.totalFound,
    required this.totalExcluded,
    required this.totalNoHtml,
  });
  final String sessionId;
  final String categoryKey;
  final String categoryName;
  final List<ExploreCandidate> candidates;
  final int totalFound;
  final int totalExcluded;
  final int totalNoHtml;
}

class GeneratedPaperItem {
  const GeneratedPaperItem({
    required this.paperId,
    required this.jobId,
    required this.title,
  });

  final String paperId;
  final String jobId;
  final String title;
}

class ExploreGenerateResult {
  const ExploreGenerateResult({
    required this.generatedCount,
    required this.skippedCount,
    this.generatedPapers = const <GeneratedPaperItem>[],
  });
  final int generatedCount;
  final int skippedCount;
  final List<GeneratedPaperItem> generatedPapers;
}

enum ExploreScreenState {
  initial,
  loading,
  results,
  empty,
  generating,
  generated,
  error,
}
