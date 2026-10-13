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
  });

  factory ArxivDailyCount.fromJson(Map<String, Object?> value) {
    final count = value['count'];
    final localDate = value['local_date'];
    final updatedAt = value['updated_at'];
    final timezone = value['timezone'];
    final active = value['active'];
    if (count is! int ||
        count < 0 ||
        localDate is! String ||
        updatedAt is! String ||
        timezone is! String ||
        active is! bool) {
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
    );
  }

  final String localDate;
  final int count;
  final DateTime updatedAt;
  final String timezone;
  final bool active;
}

class DashboardSummary {
  const DashboardSummary({
    required this.total,
    required this.statusCounts,
    required this.arxivToday,
  });

  final int total;
  final DashboardStatusCounts statusCounts;
  final ArxivDailyCount? arxivToday;
}
