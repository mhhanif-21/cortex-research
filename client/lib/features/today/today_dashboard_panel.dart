// Menampilkan ringkasan riset editorial dengan hitungan backend yang asli.
import 'package:flutter/material.dart';
import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/research_design.dart';
import '../../core/ui/app_state_views.dart';
import '../core_workflows/core_workflow_repository.dart';
import 'dashboard_models.dart';
import 'arxiv_daily_summary_panel.dart';

/// Kartu metrik utama dengan rincian arXiv opsional bagi pemanggil existing.
class TodayDashboardPanel extends StatelessWidget {
  /// Mengikat hasil dashboard tanpa mengarang angka ketika pemuatan gagal.
  const TodayDashboardPanel({
    super.key,
    required this.result,
    required this.onRefresh,
    this.showDiscovery = true,
  });
  final CoreWorkflowResult<DashboardSummary> result;
  final VoidCallback onRefresh;
  final bool showDiscovery;

  /// Memisahkan status gagal dari nilai nol yang benar-benar disediakan server.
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
    final metrics = result.value!.researchMetrics;
    final tokens = context.appThemeTokens;
    final labels = <String, int>{
      'Unique in reports': metrics.reportsGenerated,
      'Rejected by you': metrics.rejectedByUser,
      'Selected by LLM': metrics.selectedByLlm,
      'Skipped by LLM': metrics.skippedByLlm,
    }.entries.toList();
    return Column(
      key: const ValueKey('today-dashboard-status-summary'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        ResearchCard(
          accented: true,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                'All-time Research',
                style: TextStyle(
                  fontFamily: 'JetBrainsMono',
                  fontSize: 11,
                  letterSpacing: 1.2,
                  color: tokens.heroForeground,
                ),
              ),
              const SizedBox(height: 12),
              Row(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: [
                  Flexible(
                    flex: 3,
                    child: FittedBox(
                      fit: BoxFit.scaleDown,
                      child: Text(
                        metrics.totalProcessed?.toString() ?? 'Unavailable',
                        style: researchTitleStyle(
                          context,
                          size: 36,
                          height: .95,
                          color: tokens.heroForeground,
                        ),
                      ),
                    ),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    flex: 2,
                    child: Text(
                      'Total Papers Processed',
                      style: TextStyle(
                        fontSize: 13,
                        color: tokens.heroForeground,
                      ),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 18),
              Container(
                decoration: BoxDecoration(
                  color: tokens.heroForeground.withValues(alpha: .08),
                  borderRadius: BorderRadius.circular(18),
                ),
                child: LayoutBuilder(
                  builder: (context, constraints) {
                    final scale =
                        MediaQuery.textScalerOf(context).scale(14) / 14;
                    final columns = scale > 1.5
                        ? 1
                        : constraints.maxWidth >= 300 && scale <= 1.2
                        ? 4
                        : 2;
                    return IntrinsicHeight(
                      child: Row(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          for (var col = 0; col < columns; col++) ...[
                            if (col > 0) const SizedBox(width: 6),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.stretch,
                                children: [
                                  for (
                                    var row = 0;
                                    row < labels.length ~/ columns;
                                    row++
                                  ) ...[
                                    if (row > 0) const SizedBox(height: 8),
                                    Expanded(
                                      child: _ResearchMetric(
                                        label: labels[row * columns + col].key,
                                        value:
                                            labels[row * columns + col].value,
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
              ),
            ],
          ),
        ),
        if (showDiscovery) ...[
          const SizedBox(height: 24),
          ArxivDailySummaryPanel(
            onRefresh: onRefresh,
            global: result.value!.arxivGlobal,
            active: result.value!.arxivToday,
          ),
        ],
      ],
    );
  }
}

/// Menjaga empat sel ringkasan sama besar tanpa mengunci tinggi teks.
class _ResearchMetric extends StatelessWidget {
  const _ResearchMetric({required this.label, required this.value});
  final String label;
  final int value;

  /// Mengikuti tinggi intrinsik terbesar agar angka dan label tidak terpotong.
  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final unique = label == 'Unique in reports';
    final caption = Text(
      unique ? 'Unique in\nreports' : label,
      textAlign: TextAlign.center,
      maxLines: unique ? 2 : null,
      softWrap: !unique,
      style: TextStyle(fontSize: 11, height: 1.3, color: tokens.heroForeground),
    );
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 10),
      child: Column(
        mainAxisAlignment: MainAxisAlignment.start,
        children: [
          Text(
            '$value',
            textAlign: TextAlign.center,
            style: researchTitleStyle(
              context,
              size: 21,
              color: tokens.heroForeground,
            ),
          ),
          const SizedBox(height: 5),
          if (unique)
            FittedBox(fit: BoxFit.scaleDown, child: caption)
          else
            caption,
        ],
      ),
    );
  }
}
