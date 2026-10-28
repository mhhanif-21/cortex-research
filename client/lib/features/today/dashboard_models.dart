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
    this.announcementDate,
    this.dataStatus = 'unavailable',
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
      announcementDate: value['announcement_date'] as String?,
      dataStatus: value['data_status'] as String? ?? 'unavailable',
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
  final String? announcementDate;
  final String dataStatus;
  final List<ArxivCategoryCount> categories;
}

class ArxivCategoryCount {
  const ArxivCategoryCount({
    required this.categoryCode,
    required this.count,
    this.name,
  });

  factory ArxivCategoryCount.fromJson(Map<String, Object?> value) {
    final categoryCode = value['category_code'];
    final count = value['count'];
    if (categoryCode is! String ||
        categoryCode.isEmpty ||
        count is! int ||
        count < 0) {
      throw const FormatException();
    }
    return ArxivCategoryCount(
      categoryCode: categoryCode,
      count: count,
      name: value['name'] as String?,
    );
  }

  final String categoryCode;
  final String? name;
  final int count;
}

class ResearchMetrics {
  const ResearchMetrics({
    this.totalProcessed,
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

    final processed = value['total_processed'];
    if (processed != null && (processed is! int || processed < 0)) {
      throw const FormatException();
    }
    return ResearchMetrics(
      totalProcessed: processed as int?,
      reportsGenerated: count('reports_generated'),
      rejectedByUser: count('rejected_by_user'),
      selectedByLlm: count('selected_by_llm'),
      skippedByLlm: count('skipped_by_llm'),
    );
  }

  final int? totalProcessed;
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
    this.arxivGlobal,
  });

  final int total;
  final DashboardStatusCounts statusCounts;
  final ArxivDailyCount? arxivToday;
  final ResearchMetrics researchMetrics;
  final ArxivGlobalSummary? arxivGlobal;
}

/// Snapshot arXiv global yang tetap terpisah dari pilihan aktif akun.
class ArxivGlobalSummary {
  /// Mengikat jumlah unik, domain, tanggal dan metadata sumber yang tersedia.
  const ArxivGlobalSummary({
    required this.totalUnique,
    required this.categories,
    required this.announcementDate,
    required this.updatedAt,
    required this.dataStatus,
    required this.sourceTimezone,
  });
  final int totalUnique;
  final List<ArxivMainCategoryCount> categories;
  final String announcementDate;
  final DateTime updatedAt;
  final String dataStatus;
  final String sourceTimezone;

  /// Menolak hitungan atau struktur snapshot global yang tidak lengkap.
  factory ArxivGlobalSummary.fromJson(Map<String, Object?> value) {
    final total = value['total_unique'];
    final raw = value['categories'];
    final updated = DateTime.tryParse('${value['updated_at']}');
    if (total is! int ||
        total < 0 ||
        raw is! List ||
        raw.length != 8 ||
        updated == null ||
        value['announcement_date'] is! String ||
        value['source_timezone'] is! String ||
        !const [
          'fresh',
          'stale',
          'no_announcement',
        ].contains(value['data_status'])) {
      throw const FormatException();
    }
    final groups = raw
        .map((entry) {
          if (entry is! Map ||
              entry['key'] is! String ||
              entry['name'] is! String ||
              entry['count'] is! int ||
              (entry['count'] as int) < 0) {
            throw const FormatException();
          }
          return ArxivMainCategoryCount(
            key: entry['key'] as String,
            name: entry['name'] as String,
            count: entry['count'] as int,
          );
        })
        .toList(growable: false);
    if (groups.map((entry) => entry.key).toSet().length != 8) {
      throw const FormatException();
    }
    return ArxivGlobalSummary(
      totalUnique: total,
      categories: groups,
      announcementDate: value['announcement_date'] as String,
      updatedAt: updated,
      sourceTimezone: value['source_timezone'] as String,
      dataStatus: value['data_status'] as String,
    );
  }
}

/// Nama domain utama dari server beserta jumlah paper unik di dalamnya.
class ArxivMainCategoryCount {
  /// Mengikat identitas katalog, label dan jumlah terverifikasi.
  const ArxivMainCategoryCount({
    required this.key,
    required this.name,
    required this.count,
  });
  final String key;
  final String name;
  final int count;
}
