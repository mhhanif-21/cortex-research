// Menyediakan dua pintasan riset dengan ukuran seimbang dan handler nyata.
import 'package:flutter/material.dart';
import 'app_controls.dart';
import 'research_design.dart';

/// Menyatukan pintasan Today dan Activity tanpa memasukkan logika navigasi.
class ResearchTaskActions extends StatelessWidget {
  /// Mengikat aksi Explore dan Manual arXiv dari layar pemanggil.
  const ResearchTaskActions({
    super.key,
    required this.onExplore,
    required this.onManual,
    this.keyPrefix = 'today',
  });
  final VoidCallback onExplore;
  final VoidCallback onManual;
  final String keyPrefix;

  /// Membungkus tombol menjadi satu kolom hanya ketika lebar atau font memerlukannya.
  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      const ResearchEyebrow('New task'),
      const SizedBox(height: 6),
      Text('Start a research task', style: researchTitleStyle(context)),
      const SizedBox(height: 12),
      LayoutBuilder(
        builder: (context, constraints) {
          final stacked =
              constraints.maxWidth < 330 ||
              MediaQuery.textScalerOf(context).scale(14) > 20;
          final width = stacked
              ? constraints.maxWidth
              : (constraints.maxWidth - 10) / 2;
          return Wrap(
            spacing: 10,
            runSpacing: 10,
            children: [
              SizedBox(
                width: width,
                child: AppPrimaryButton(
                  key: ValueKey('$keyPrefix-custom-research'),
                  label: 'Explore',
                  icon: Icons.explore_outlined,
                  onPressed: onExplore,
                  expand: true,
                ),
              ),
              SizedBox(
                width: width,
                child: AppPrimaryButton(
                  key: ValueKey('$keyPrefix-manual-arxiv'),
                  label: 'Manual arXiv',
                  icon: Icons.add_link,
                  onPressed: onManual,
                  expand: true,
                  tone: AppButtonTone.secondary,
                ),
              ),
            ],
          );
        },
      ),
    ],
  );
}
