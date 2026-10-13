// Purpose: model data untuk fitur pencarian paper kustom sesuai permintaan.

class ExploreCategory {
  const ExploreCategory({required this.key, required this.name});
  final String key;
  final String name;
}

const availableCategories = <ExploreCategory>[
  ExploreCategory(key: 'ai', name: 'Artificial Intelligence'),
  ExploreCategory(key: 'machine-learning', name: 'Machine Learning'),
  ExploreCategory(key: 'nlp', name: 'Natural Language Processing'),
  ExploreCategory(key: 'computer-vision', name: 'Computer Vision'),
  ExploreCategory(key: 'information-retrieval', name: 'Information Retrieval'),
  ExploreCategory(key: 'statistical-ml', name: 'Statistical Machine Learning'),
];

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
