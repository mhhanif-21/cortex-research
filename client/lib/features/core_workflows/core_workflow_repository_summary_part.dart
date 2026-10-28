// Bagian repositori ringkasan dashboard dari endpoint Core bertipe.

part of 'core_workflow_repository.dart';

extension CoreDashboardRepository on CoreWorkflowRepository {
  /// Memuat hitungan status sepanjang waktu dan penghitung arXiv lokal.
  Future<CoreWorkflowResult<DashboardSummary>> loadDashboardSummary() async {
    final result = await _client.fetch<Object?>(
      ApiQuery<Object?>(
        path: '/v1/dashboard/summary',
        metadata: _metadataFactory(),
      ),
    );
    if (!result.isSuccess) return CoreWorkflowResult.failure(result.error);
    try {
      final value = requireJsonObject(result.value);
      final counts = requireJsonObject(value['status_counts']);
      final statusCounts = DashboardStatusCounts.fromJson(counts);
      final total = value['total'];
      if (total is! int || total < 0) throw const FormatException();
      final arxivValue = value['arxiv_today'];
      final metricsValue = requireJsonObject(value['research_metrics']);
      return CoreWorkflowResult.ready(
        DashboardSummary(
          total: total,
          arxivGlobal: value['arxiv_global'] == null
              ? null
              : ArxivGlobalSummary.fromJson(
                  requireJsonObject(value['arxiv_global']),
                ),
          statusCounts: statusCounts,
          researchMetrics: ResearchMetrics.fromJson(metricsValue),
          arxivToday: arxivValue == null
              ? null
              : ArxivDailyCount.fromJson(requireJsonObject(arxivValue)),
        ),
      );
    } on FormatException {
      return CoreWorkflowResult<DashboardSummary>.failure(
        ApiError.fromStatusCode(500),
      );
    }
  }
}
