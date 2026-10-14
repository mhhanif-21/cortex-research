// Purpose: merangkum komposisi kategori dan membuka daftar tawaran harian.

import 'package:flutter/material.dart';

import '../core_workflows/core_workflow_repository.dart';

class DailyOffersSummaryPanel extends StatelessWidget {
  const DailyOffersSummaryPanel({
    super.key,
    required this.snapshot,
    required this.onOpen,
  });

  final DailyListSnapshot snapshot;
  final VoidCallback onOpen;

  @override
  Widget build(BuildContext context) {
    final counts = <String, int>{};
    for (final paper in snapshot.papers.take(10)) {
      final category = paper.category.trim().isEmpty
          ? 'Uncategorized'
          : paper.category.trim();
      counts.update(category, (count) => count + 1, ifAbsent: () => 1);
    }
    final categories = counts.entries.toList()
      ..sort((left, right) => left.key.compareTo(right.key));
    return Card(
      key: const ValueKey('today-daily-offers-summary'),
      child: InkWell(
        onTap: onOpen,
        borderRadius: BorderRadius.circular(12),
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              Row(
                children: <Widget>[
                  const Expanded(
                    child: Text(
                      'Today’s offers',
                      style: TextStyle(fontWeight: FontWeight.w700),
                    ),
                  ),
                  Text('${snapshot.papers.length} papers'),
                ],
              ),
              Text(snapshot.localDate),
              const SizedBox(height: 10),
              if (categories.isEmpty)
                const Text('No category breakdown is available.')
              else
                Wrap(
                  spacing: 8,
                  runSpacing: 4,
                  children: categories
                      .map(
                        (item) =>
                            Chip(label: Text('${item.key}: ${item.value}')),
                      )
                      .toList(growable: false),
                ),
              const SizedBox(height: 8),
              Align(
                alignment: Alignment.centerRight,
                child: TextButton.icon(
                  key: const ValueKey('today-open-daily-offers'),
                  onPressed: onOpen,
                  icon: const Icon(Icons.arrow_forward),
                  label: const Text('Review up to 10 papers'),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
