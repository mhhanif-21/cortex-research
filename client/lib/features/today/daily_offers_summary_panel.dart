// Purpose: merangkum komposisi kategori dan membuka daftar tawaran harian.
// Panel memakai komponen bersama core/ui dan token tema aktif.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';
import '../core_workflows/core_workflow_repository.dart';

/// Ringkasan jumlah paper dan kategori tawaran harian dengan aksi buka.
class DailyOffersSummaryPanel extends StatelessWidget {
  /// Membuat panel ringkasan dari snapshot daftar harian nyata.
  const DailyOffersSummaryPanel({
    super.key,
    required this.snapshot,
    required this.onOpen,
  });

  final DailyListSnapshot snapshot;
  final VoidCallback onOpen;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    final counts = <String, int>{};
    for (final paper in snapshot.papers.take(10)) {
      final category = paper.category.trim().isEmpty
          ? 'Uncategorized'
          : paper.category.trim();
      counts.update(category, (count) => count + 1, ifAbsent: () => 1);
    }
    final categories = counts.entries.toList()
      ..sort((left, right) => left.key.compareTo(right.key));
    return Container(
      key: const ValueKey('today-daily-offers-summary'),
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: tokens.copperTint,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: tokens.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Wrap(
            spacing: 12,
            runSpacing: 8,
            alignment: WrapAlignment.spaceBetween,
            children: <Widget>[
              Text(
                'Today’s offers',
                style: TextStyle(
                  fontSize: 16,
                  fontWeight: FontWeight.w700,
                  color: tokens.ink,
                ),
              ),
              Text(
                '${snapshot.papers.length} papers',
                style: TextStyle(
                  fontSize: 24,
                  fontWeight: FontWeight.w700,
                  color: tokens.ink,
                ),
              ),
            ],
          ),
          const SizedBox(height: 4),
          Text(
            snapshot.localDate,
            style: TextStyle(fontSize: 12.5, color: tokens.inkSoft),
          ),
          const SizedBox(height: 10),
          if (snapshot.papers.length > 10)
            const Text('Category breakdown for the first 10 papers'),
          if (categories.isEmpty)
            Text(
              'No category breakdown is available.',
              style: TextStyle(fontSize: 13, color: tokens.ink2),
            )
          else
            LayoutBuilder(
              builder: (context, constraints) {
                final columns =
                    constraints.maxWidth < 340 ||
                        MediaQuery.textScalerOf(context).scale(14) > 20
                    ? 1
                    : 2;
                final width =
                    (constraints.maxWidth - (columns - 1) * 8) / columns;
                return Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    for (final item in categories)
                      SizedBox(
                        key: ValueKey('offer-category-${item.key}'),
                        width: width,
                        child: Padding(
                          padding: const EdgeInsets.symmetric(vertical: 8),
                          child: Text(
                            '${item.key}: ${item.value}',
                            style: TextStyle(color: tokens.ink2),
                          ),
                        ),
                      ),
                  ],
                );
              },
            ),
          const SizedBox(height: 8),
          AppPrimaryButton(
            key: const ValueKey('today-open-daily-offers'),
            label: 'Review up to 10 papers',
            expand: true,
            icon: Icons.arrow_forward,
            onPressed: onOpen,
          ),
        ],
      ),
    );
  }
}
