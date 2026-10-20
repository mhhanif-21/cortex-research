// Menampilkan daftar bab User guide dari copy board yang disetujui.
// Memilih bab memanggil onOpenArticle agar lead dapat mengarahkan artikelnya.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme.dart';
import 'help_guide_content.dart';
import 'help_scaffold.dart';

/// Layar daftar bab User guide beserta ringkasan tiap bab.
class UserGuideScreen extends StatelessWidget {
  /// Membuat layar panduan dengan aksi membuka artikel dan kembali.
  const UserGuideScreen({super.key, this.onOpenArticle, this.onBack});

  final ValueChanged<int>? onOpenArticle;
  final VoidCallback? onBack;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return HelpScaffold(
      title: 'User guide',
      subtitle: '10 chapters',
      onBack: onBack,
      child: ListView(
        padding: EdgeInsets.zero,
        children: <Widget>[
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 6, 20, 0),
            child: Text(
              'Everything Cortex Research does, in the order you will meet it.',
              style: TextStyle(
                fontSize: 13,
                height: 1.5,
                color: tokens.inkSoft,
              ),
            ),
          ),
          const SizedBox(height: 12),
          for (final chapter in HelpGuide.chapters)
            HelpLinkRow(
              title: chapter.title,
              subtitle: chapter.summary,
              leading: SizedBox(
                width: 28,
                child: Text(
                  '${chapter.number}',
                  textAlign: TextAlign.center,
                  style: AppTextStyles.serif(
                    fontSize: 20,
                    color: tokens.copper,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
              onTap: onOpenArticle == null
                  ? null
                  : () => onOpenArticle!(chapter.number),
            ),
          const SizedBox(height: 24),
        ],
      ),
    );
  }
}
