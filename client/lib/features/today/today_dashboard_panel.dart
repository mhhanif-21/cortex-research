// Purpose: menampilkan metrik riset sepanjang waktu dan panel arXiv harian.
// Seluruh tampilan memakai komponen bersama core/ui dan token tema aktif.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_rows.dart';
import '../../core/ui/app_state_views.dart';
import '../../core/utils/date_time.dart';
import '../core_workflows/core_workflow_repository.dart';
import 'dashboard_models.dart';

/// Panel ringkasan dashboard Today beserta penghitung arXiv harian.
class TodayDashboardPanel extends StatelessWidget {
  /// Membuat panel dengan hasil ringkasan dan aksi refresh.
  const TodayDashboardPanel({
    super.key,
    required this.result,
    required this.onRefresh,
  });

  final CoreWorkflowResult<DashboardSummary> result;
  final VoidCallback onRefresh;

  @override
  Widget build(BuildContext context) {
    if (!result.isReady || result.value == null) {
      final loading = result.state == CoreWorkflowState.empty;
      return AppStatusBanner(
        key: const ValueKey('today-dashboard-summary-state'),
        message: loading
            ? 'Loading dashboard summary...'
            : 'Dashboard summary is unavailable.',
        tone: loading ? AppStatusTone.info : AppStatusTone.error,
        actionLabel: loading ? null : 'Try again',
        onAction: loading ? null : onRefresh,
      );
    }

    final summary = result.value!;
    final metrics = summary.researchMetrics;
    return Column(
      key: const ValueKey('today-dashboard-status-summary'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        const AppSectionHeader(title: 'All-time Research'),
        _ResearchMetric(label: 'Total papers', value: summary.total),
        const SizedBox(height: 8),
        LayoutBuilder(
          builder: (context, constraints) {
            final columns = MediaQuery.textScalerOf(context).scale(14) > 20
                ? 1
                : 2;
            final width = (constraints.maxWidth - (columns - 1) * 8) / columns;
            final values = <String, int>{
              'Unique papers in reports': metrics.reportsGenerated,
              'Rejected by you': metrics.rejectedByUser,
              'Selected by LLM': metrics.selectedByLlm,
              'Skipped by LLM': metrics.skippedByLlm,
            };
            return Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                for (final item in values.entries)
                  SizedBox(
                    width: width,
                    child: _ResearchMetric(label: item.key, value: item.value),
                  ),
              ],
            );
          },
        ),
        const SizedBox(height: 12),
        _ArxivCountCard(count: summary.arxivToday),
      ],
    );
  }
}

/// Kartu penghitung paper arXiv harian beserta rincian kategori.
class _ArxivCountCard extends StatelessWidget {
  const _ArxivCountCard({required this.count});

  final ArxivDailyCount? count;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final item = count;
    if (item == null) {
      return const AppListRow(
        key: ValueKey('today-arxiv-count-unavailable'),
        leading: Icon(Icons.insights_outlined),
        title: 'New arXiv papers today',
        subtitle: 'No active daily schedule.',
      );
    }
    return Column(
      key: const ValueKey('today-arxiv-count'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        AppListRow(
          leading: const Icon(Icons.insights_outlined),
          title: 'New arXiv papers today',
          subtitle: '${item.localDate} · ${item.timezone}',
          trailing: Text(
            '${item.count}',
            style: TextStyle(
              fontSize: 22,
              fontWeight: FontWeight.w700,
              color: tokens.ink,
            ),
          ),
        ),
        if (item.categories.isNotEmpty) ...<Widget>[
          const SizedBox(height: 8),
          const AppSectionHeader(title: 'By arXiv category'),
          ...item.categories.map(
            (category) => AppListRow(
              key: ValueKey('today-arxiv-category-${category.categoryCode}'),
              title: category.categoryCode,
              trailing: Text(
                '${category.count}',
                style: TextStyle(color: tokens.ink2),
              ),
            ),
          ),
        ],
        const SizedBox(height: 8),
        AppListRow(
          key: const ValueKey('today-arxiv-updated-at'),
          title: 'arXiv data updated',
          subtitle: formatAuditTimestamp(item.updatedAt),
        ),
      ],
    );
  }
}

/// Karta metrik memisahkan angka dan label dengan tinggi mengikuti isi.
class _ResearchMetric extends StatelessWidget {
  const _ResearchMetric({required this.label, required this.value});
  final String label;
  final int value;

  /// Menampilkan nilai asli tanpa pemotongan teks atau perubahan penghitungan.
  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: tokens.surface,
        border: Border.all(color: tokens.border),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            '$value',
            style: TextStyle(
              fontSize: 24,
              fontWeight: FontWeight.w700,
              color: tokens.ink,
            ),
          ),
          const SizedBox(height: 6),
          Text(label, style: TextStyle(color: tokens.inkSoft)),
        ],
      ),
    );
  }
}
