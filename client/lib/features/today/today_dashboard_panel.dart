// Purpose: menampilkan metrik riset sepanjang waktu dan panel arXiv harian.

import 'package:flutter/material.dart';

import '../../core/utils/date_time.dart';
import '../core_workflows/core_workflow_repository.dart';
import 'dashboard_models.dart';

class TodayDashboardPanel extends StatelessWidget {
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
      return Card(
        key: const ValueKey('today-dashboard-summary-state'),
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Row(
            children: <Widget>[
              Expanded(
                child: Text(
                  loading
                      ? 'Loading dashboard summary...'
                      : 'Dashboard summary is unavailable.',
                ),
              ),
              if (!loading)
                IconButton(
                  tooltip: 'Refresh dashboard summary',
                  onPressed: onRefresh,
                  icon: const Icon(Icons.refresh),
                ),
            ],
          ),
        ),
      );
    }

    final summary = result.value!;
    final metrics = summary.researchMetrics;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Card(
          key: const ValueKey('today-dashboard-status-summary'),
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                const Text(
                  'All-time Research',
                  style: TextStyle(fontWeight: FontWeight.w700),
                ),
                const SizedBox(height: 10),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: <Widget>[
                    _MetricCount(
                      label: 'Unique papers in reports',
                      count: metrics.reportsGenerated,
                    ),
                    _MetricCount(
                      label: 'Rejected by you',
                      count: metrics.rejectedByUser,
                    ),
                    _MetricCount(
                      label: 'Selected by LLM',
                      count: metrics.selectedByLlm,
                    ),
                    _MetricCount(
                      label: 'Skipped by LLM',
                      count: metrics.skippedByLlm,
                    ),
                    _MetricCount(label: 'Total papers', count: summary.total),
                  ],
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 8),
        _ArxivCountCard(count: summary.arxivToday),
      ],
    );
  }
}

class _MetricCount extends StatelessWidget {
  const _MetricCount({required this.label, required this.count});

  final String label;
  final int count;

  @override
  Widget build(BuildContext context) =>
      Chip(label: Text('$label: $count'), visualDensity: VisualDensity.compact);
}

class _ArxivCountCard extends StatelessWidget {
  const _ArxivCountCard({required this.count});

  final ArxivDailyCount? count;

  @override
  Widget build(BuildContext context) {
    if (count == null) {
      return const Card(
        key: ValueKey('today-arxiv-count-unavailable'),
        child: ListTile(
          leading: Icon(Icons.insights_outlined),
          title: Text('New arXiv papers today'),
          subtitle: Text('No active daily schedule.'),
        ),
      );
    }
    final item = count!;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Card(
          key: const ValueKey('today-arxiv-count'),
          child: ListTile(
            leading: const Icon(Icons.insights_outlined),
            title: const Text('New arXiv papers today'),
            subtitle: Text('${item.localDate} · ${item.timezone}'),
            trailing: Text(
              '${item.count}',
              style: Theme.of(context).textTheme.headlineSmall,
            ),
          ),
        ),
        if (item.categories.isNotEmpty)
          Card(
            key: const ValueKey('today-arxiv-categories'),
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  const Text('By arXiv category'),
                  const SizedBox(height: 8),
                  ...item.categories.map(
                    (category) => Padding(
                      padding: const EdgeInsets.symmetric(vertical: 3),
                      child: Row(
                        children: <Widget>[
                          Expanded(child: Text(category.categoryCode)),
                          Text('${category.count}'),
                        ],
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ),
        Card(
          key: const ValueKey('today-arxiv-updated-at'),
          child: ListTile(
            leading: const Icon(Icons.schedule),
            title: const Text('arXiv data updated'),
            subtitle: Text(formatAuditTimestamp(item.updatedAt)),
          ),
        ),
      ],
    );
  }
}
