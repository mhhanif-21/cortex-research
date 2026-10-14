// Purpose: memetakan ringkasan dashboard dan penghitung arXiv ke model tampilan.

class DashboardStatusCounts {
  const DashboardStatusCounts({
    required this.discovered,
    required this.offered,
    required this.pendingTriage,
    required this.accepted,
    required this.rejected,
    required this.failed,
    required this.deferred,
    required this.processing,
  });

  factory DashboardStatusCounts.fromJson(Map<String, Object?> value) {
    int count(String key) {
      final parsed = value[key];
      if (parsed is! int || parsed < 0) throw const FormatException();
      return parsed;
    }

    return DashboardStatusCounts(
      discovered: count('discovered'),
      offered: count('offered'),
      pendingTriage: count('pending_triage'),
      accepted: count('accepted'),
      rejected: count('rejected'),
      failed: count('failed'),
      deferred: count('deferred'),
      processing: count('processing'),
    );
  }

  final int discovered;
  final int offered;
  final int pendingTriage;
  final int accepted;
  final int rejected;
  final int failed;
  final int deferred;
  final int processing;
}

class ArxivDailyCount {
  const ArxivDailyCount({
    required this.localDate,
    required this.count,
    required this.updatedAt,
    required this.timezone,
    required this.active,
    this.categories = const <ArxivCategoryCount>[],
  });

  factory ArxivDailyCount.fromJson(Map<String, Object?> value) {
    final count = value['count'];
    final localDate = value['local_date'];
    final updatedAt = value['updated_at'];
    final timezone = value['timezone'];
    final active = value['active'];
    final rawCategories = value['categories'];
    if (count is! int ||
        count < 0 ||
        localDate is! String ||
        updatedAt is! String ||
        timezone is! String ||
        active is! bool ||
        (rawCategories != null && rawCategories is! List)) {
      throw const FormatException();
    }
    final parsedUpdatedAt = DateTime.tryParse(updatedAt);
    if (parsedUpdatedAt == null) throw const FormatException();
    return ArxivDailyCount(
      localDate: localDate,
      count: count,
      updatedAt: parsedUpdatedAt,
      timezone: timezone,
      active: active,
      categories: (rawCategories as List? ?? const <Object?>[])
          .map((item) {
            if (item is! Map) throw const FormatException();
            return ArxivCategoryCount.fromJson(Map<String, Object?>.from(item));
          })
          .toList(growable: false),
    );
  }

  final String localDate;
  final int count;
  final DateTime updatedAt;
  final String timezone;
  final bool active;
  final List<ArxivCategoryCount> categories;
}

class ArxivCategoryCount {
  const ArxivCategoryCount({required this.categoryCode, required this.count});

  factory ArxivCategoryCount.fromJson(Map<String, Object?> value) {
    final categoryCode = value['category_code'];
    final count = value['count'];
    if (categoryCode is! String ||
        categoryCode.isEmpty ||
        count is! int ||
        count < 0) {
      throw const FormatException();
    }
    return ArxivCategoryCount(categoryCode: categoryCode, count: count);
  }

  final String categoryCode;
  final int count;
}

class ResearchMetrics {
  const ResearchMetrics({
    required this.reportsGenerated,
    required this.rejectedByUser,
    required this.selectedByLlm,
    required this.skippedByLlm,
  });

  factory ResearchMetrics.fromJson(Map<String, Object?> value) {
    int count(String key) {
      final parsed = value[key];
      if (parsed is! int || parsed < 0) throw const FormatException();
      return parsed;
    }

    return ResearchMetrics(
      reportsGenerated: count('reports_generated'),
      rejectedByUser: count('rejected_by_user'),
      selectedByLlm: count('selected_by_llm'),
      skippedByLlm: count('skipped_by_llm'),
    );
  }

  final int reportsGenerated;
  final int rejectedByUser;
  final int selectedByLlm;
  final int skippedByLlm;
}

class DashboardSummary {
  const DashboardSummary({
    required this.total,
    required this.statusCounts,
    required this.arxivToday,
    required this.researchMetrics,
  });

  final int total;
  final DashboardStatusCounts statusCounts;
  final ArxivDailyCount? arxivToday;
  final ResearchMetrics researchMetrics;
}
