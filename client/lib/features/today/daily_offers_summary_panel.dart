// Merangkum tawaran nyata dengan preview singkat dan pintu masuk pemilihan.
import 'package:flutter/material.dart';
import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';
import '../../core/ui/research_design.dart';
import '../core_workflows/core_workflow_repository.dart';

/// Kartu tawaran dengan dua preview agar halaman utama tetap ringkas.
class DailyOffersSummaryPanel extends StatelessWidget {
  /// Mengikat tanggal daftar dan aksi pemilihan ke snapshot server.
  const DailyOffersSummaryPanel({
    super.key,
    required this.snapshot,
    required this.onOpen,
  });
  final DailyListSnapshot snapshot;
  final VoidCallback onOpen;

  /// Mempertahankan tanggal fallback serta menampilkan judul dan penulis asli.
  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return ResearchCard(
      key: const ValueKey('today-daily-offers-summary'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            'Today’s offers',
            style: TextStyle(
              fontFamily: 'JetBrainsMono',
              fontSize: 11,
              letterSpacing: 1.3,
              color: tokens.copper,
            ),
          ),
          const SizedBox(height: 4),
          Text(
            snapshot.localDate,
            style: TextStyle(fontSize: 12, color: tokens.inkSoft),
          ),
          const SizedBox(height: 14),
          Row(
            crossAxisAlignment: CrossAxisAlignment.end,
            children: [
              Flexible(
                child: FittedBox(
                  fit: BoxFit.scaleDown,
                  child: Text(
                    '${snapshot.papers.length}',
                    style: researchTitleStyle(context, size: 32, height: 1),
                  ),
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                flex: 5,
                child: Text(
                  snapshot.papers.length == 1
                      ? 'paper offered today'
                      : 'papers offered today',
                  style: researchTitleStyle(context, size: 17),
                ),
              ),
            ],
          ),
          const SizedBox(height: 16),
          for (final paper in snapshot.papers.take(2))
            Container(
              key: ValueKey('offer-preview-${paper.id}'),
              padding: const EdgeInsets.symmetric(vertical: 12),
              decoration: BoxDecoration(
                border: Border(top: BorderSide(color: tokens.borderSoft)),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    paper.title,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: researchTitleStyle(context, size: 16, height: 1.25),
                  ),
                  const SizedBox(height: 4),
                  Text(
                    [
                      paper.authors.join(', '),
                      paper.category,
                    ].where((value) => value.isNotEmpty).join(' · '),
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      fontSize: 12,
                      height: 1.4,
                      color: tokens.inkSoft,
                    ),
                  ),
                ],
              ),
            ),
          if (snapshot.papers.length > 2)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 8),
              child: Text(
                '+ ${snapshot.papers.length - 2} more papers',
                style: TextStyle(color: tokens.inkSoft),
              ),
            ),
          const SizedBox(height: 10),
          AppPrimaryButton(
            key: const ValueKey('today-open-daily-offers'),
            label: 'Select papers',
            expand: true,
            icon: Icons.arrow_forward,
            onPressed: onOpen,
          ),
        ],
      ),
    );
  }
}
