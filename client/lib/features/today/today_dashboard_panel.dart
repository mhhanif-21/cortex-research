// Purpose: menampilkan hitungan status dan penghitung arXiv pada dashboard Today.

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
    final counts = summary.statusCounts;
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
                Row(
                  children: <Widget>[
                    const Expanded(
                      child: Text(
                        'All-time research',
                        style: TextStyle(fontWeight: FontWeight.w700),
                      ),
                    ),
                    Text('${summary.total} total'),
                  ],
                ),
                const SizedBox(height: 12),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: <Widget>[
                    _StatusCount(label: 'Discovered', count: counts.discovered),
                    _StatusCount(label: 'Offered', count: counts.offered),
                    _StatusCount(
                      label: 'Pending triage',
                      count: counts.pendingTriage,
                    ),
                    _StatusCount(label: 'Accepted', count: counts.accepted),
                    _StatusCount(label: 'Rejected', count: counts.rejected),
                    _StatusCount(label: 'Failed', count: counts.failed),
                    _StatusCount(label: 'Deferred', count: counts.deferred),
                    _StatusCount(label: 'Processing', count: counts.processing),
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

class _StatusCount extends StatelessWidget {
  const _StatusCount({required this.label, required this.count});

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
    return Card(
      key: const ValueKey('today-arxiv-count'),
      child: ListTile(
        leading: const Icon(Icons.insights_outlined),
        title: const Text('New arXiv papers today'),
        subtitle: Text(
          '${item.localDate} · ${item.timezone} · Updated '
          '${formatAuditTimestamp(item.updatedAt)}',
        ),
        trailing: Text(
          '${item.count}',
          style: Theme.of(context).textTheme.headlineSmall,
        ),
      ),
    );
  }
}
