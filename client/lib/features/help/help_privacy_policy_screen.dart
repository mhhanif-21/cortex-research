// Menampilkan Privacy policy sebagai teks sementara dari copy board.
// Finalisasi teks tetap menunggu persetujuan pemilik produk.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import 'help_content.dart';
import 'help_scaffold.dart';

/// Layar Privacy policy dengan teks statis dari board yang disetujui.
class PrivacyPolicyScreen extends StatelessWidget {
  /// Membuat layar Privacy policy dengan aksi kembali opsional.
  const PrivacyPolicyScreen({super.key, this.onBack});

  final VoidCallback? onBack;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return HelpScaffold(
      title: 'Privacy policy',
      subtitle: HelpContent.privacyUpdated,
      onBack: onBack,
      child: ListView(
        padding: const EdgeInsets.symmetric(horizontal: 24),
        children: <Widget>[
          const SizedBox(height: 14),
          Text(
            HelpContent.privacyIntro,
            style: TextStyle(fontSize: 14, height: 1.65, color: tokens.ink2),
          ),
          for (final section in HelpContent.privacySections) ...<Widget>[
            const SizedBox(height: 22),
            Text(
              section.title,
              style: TextStyle(
                fontSize: 16,
                fontWeight: FontWeight.w700,
                color: tokens.ink,
              ),
            ),
            const SizedBox(height: 8),
            Text(
              section.body,
              style: TextStyle(fontSize: 14, height: 1.65, color: tokens.ink2),
            ),
          ],
          const SizedBox(height: 32),
        ],
      ),
    );
  }
}
