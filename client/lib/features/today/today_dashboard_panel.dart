// Purpose: menampilkan metrik riset sepanjang waktu dan panel arXiv harian.
// Seluruh tampilan memakai komponen bersama core/ui dan token tema aktif.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_rows.dart';
import '../../core/ui/app_state_views.dart';
import 'arxiv_daily_summary_panel.dart';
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
        _ResearchMetric(
          label: 'Total Papers Processed',
          value: metrics.totalProcessed,
        ),
        const SizedBox(height: 8),
        LayoutBuilder(
          builder: (context, constraints) {
            final columns = MediaQuery.textScalerOf(context).scale(14) > 20
                ? 1
                : 2;
            final values = <String, int>{
              'Unique papers in reports': metrics.reportsGenerated,
              'Rejected by you': metrics.rejectedByUser,
              'Selected by LLM': metrics.selectedByLlm,
              'Skipped by LLM': metrics.skippedByLlm,
            };
            final entries = values.entries.toList(growable: false);
            final rows = entries.length ~/ columns;
            return IntrinsicHeight(
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  for (var column = 0; column < columns; column++) ...[
                    if (column > 0) const SizedBox(width: 8),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          for (var row = 0; row < rows; row++) ...[
                            if (row > 0) const SizedBox(height: 8),
                            Expanded(
                              child: _ResearchMetric(
                                label: entries[row * columns + column].key,
                                value: entries[row * columns + column].value,
                              ),
                            ),
                          ],
                        ],
                      ),
                    ),
                  ],
                ],
              ),
            );
          },
        ),
        const SizedBox(height: 12),
        ExpansionTile(
          key: const ValueKey('today-arxiv-details'),
          title: const Text(
            'New arXiv papers',
            key: ValueKey('today-arxiv-toggle'),
          ),
          subtitle: const Text('Browse counts by category'),
          tilePadding: EdgeInsets.zero,
          children: [
            ArxivDailySummaryPanel(
              global: summary.arxivGlobal,
              active: summary.arxivToday,
            ),
          ],
        ),
      ],
    );
  }
}

/// Karta metrik memisahkan angka dan label dengan tinggi mengikuti isi.
class _ResearchMetric extends StatelessWidget {
  const _ResearchMetric({required this.label, required this.value});
  final String label;
  final int? value;

  /// Menampilkan nilai asli tanpa pemotongan teks atau perubahan penghitungan.
  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return Container(
      padding: const EdgeInsets.all(8),
      decoration: BoxDecoration(
        color: tokens.surface,
        border: Border.all(color: tokens.border),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.center,
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          Text(
            value?.toString() ?? 'Unavailable',
            textAlign: TextAlign.center,
            style: TextStyle(
              fontSize: 18,
              fontWeight: FontWeight.w700,
              color: tokens.ink,
            ),
          ),
          const SizedBox(height: 4),
          Text(
            label,
            textAlign: TextAlign.center,
            style: TextStyle(fontSize: 12, color: tokens.inkSoft),
          ),
        ],
      ),
    );
  }
}
