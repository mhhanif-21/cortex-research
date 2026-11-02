// Menampilkan halaman About dengan versi, tautan kebijakan, dan lisensi nyata.
// Tautan yang belum memiliki layar menampilkan pesan jujur, bukan halaman kosong.

import 'package:flutter/material.dart';
import '../../core/branding/cortex_brand.dart';

import '../../core/theme/app_theme.dart';
import '../../core/ui/app_overlays.dart';
import '../../core/ui/app_state_views.dart';
import 'help_content.dart';
import 'help_scaffold.dart';

/// Layar About dengan identitas aplikasi dan tautan kebijakan serta lisensi.
class AboutScreen extends StatelessWidget {
  /// Membuat layar About dengan callback tautan opsional yang aman.
  const AboutScreen({
    super.key,
    this.onOpenPrivacy,
    this.onOpenTerms,
    this.onOpenGuide,
    this.onBack,
  });

  final VoidCallback? onOpenPrivacy;
  final VoidCallback? onOpenTerms;
  final VoidCallback? onOpenGuide;
  final VoidCallback? onBack;

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return HelpScaffold(
      title: 'About',
      onBack: onBack,
      child: ListView(
        padding: EdgeInsets.zero,
        children: <Widget>[
          Padding(
            padding: const EdgeInsets.fromLTRB(28, 28, 28, 0),
            child: Column(
              children: <Widget>[
                const CortexMark(size: 72),
                const SizedBox(height: 12),
                Text.rich(
                  TextSpan(
                    children: <InlineSpan>[
                      TextSpan(
                        text: 'Cortex ',
                        style: AppTextStyles.serif(
                          fontSize: 34,
                          color: tokens.ink,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                      TextSpan(
                        text: 'Research',
                        style: AppTextStyles.serif(
                          fontSize: 34,
                          color: tokens.copper,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ],
                  ),
                  textAlign: TextAlign.center,
                ),
                const SizedBox(height: 10),
                Text(
                  HelpContent.aboutVersion,
                  style: TextStyle(fontSize: 13, color: tokens.inkSoft),
                ),
              ],
            ),
          ),
          const SizedBox(height: 26),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 20),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                HelpLinkRow(title: 'Privacy policy', onTap: onOpenPrivacy),
                HelpLinkRow(
                  title: 'Terms of use',
                  onTap:
                      onOpenTerms ??
                      () => _showUnavailable(context, 'Terms of use'),
                ),
                HelpLinkRow(
                  title: 'Open-source licenses',
                  onTap: () => showLicensePage(
                    context: context,
                    applicationName: HelpContent.aboutName,
                  ),
                ),
                HelpLinkRow(
                  title: 'Quick tour',
                  onTap:
                      onOpenGuide ??
                      () => _showUnavailable(context, 'Quick tour'),
                ),
              ],
            ),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 20, 20, 0),
            child: Text(
              HelpContent.aboutNote,
              style: TextStyle(fontSize: 13, height: 1.55, color: tokens.ink2),
            ),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 12, 20, 24),
            child: Text(
              HelpContent.aboutFooter,
              style: TextStyle(
                fontSize: 12,
                height: 1.5,
                color: tokens.inkSoft,
              ),
            ),
          ),
        ],
      ),
    );
  }

  /// Menampilkan sheet jujur untuk tautan yang belum memiliki layar.
  Future<void> _showUnavailable(BuildContext context, String label) {
    return showAppSheet<void>(
      context,
      title: label,
      builder: (_) => AppStatusBanner(
        message: '$label is not available yet.',
        tone: AppStatusTone.info,
      ),
    );
  }
}
