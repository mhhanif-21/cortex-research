// Menampilkan bagian Help and about serta Account pada layar Settings.
// Identitas akun berasal dari sesi nyata dan keluar hanya setelah konfirmasi.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_overlays.dart';
import 'settings_widgets.dart';

/// Menampilkan bantuan dan informasi akun beserta aksi keluar.
class SettingsAccountSection extends StatelessWidget {
  /// Membuat bagian akun dengan label akun dan aksi keluar.
  const SettingsAccountSection({
    super.key,
    required this.accountLabel,
    this.onSignOutRequested,
    this.onHelp,
    this.onAbout,
  });

  final String accountLabel;
  final VoidCallback? onSignOutRequested;
  final VoidCallback? onHelp;
  final VoidCallback? onAbout;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        const SettingsSectionLabel(label: 'Help and about'),
        SettingsSurface(
          child: Column(
            children: [
              SettingsRow(
                key: const ValueKey('settings-help'),
                title: 'Help',
                icon: Icons.help_outline,
                subtitle: 'User guide, FAQ and contact',
                onTap: onHelp,
                enabled: onHelp != null,
              ),
              SettingsRow(
                key: const ValueKey('settings-about'),
                title: 'About Cortex Research',
                icon: Icons.info_outline,
                onTap: onAbout,
                enabled: onAbout != null,
              ),
            ],
          ),
        ),
        const SizedBox(height: 16),
        const SettingsSectionLabel(label: 'Account'),
        SettingsSurface(
          child: Column(
            children: [
              SettingsRow(
                key: const ValueKey('settings-account'),
                title: 'Account',
                icon: Icons.person_outline,
                subtitle: accountLabel,
              ),
              SettingsRow(
                key: const ValueKey('settings-sign-out'),
                title: 'Sign out',
                icon: Icons.logout,
                enabled: onSignOutRequested != null,
                onTap: onSignOutRequested == null
                    ? null
                    : () => _confirmSignOut(context),
              ),
              Padding(
                padding: const EdgeInsets.fromLTRB(20, 14, 20, 24),
                child: Text(
                  'Signing out removes your session from this device. Your papers and reports stay in your workspace.',
                  style: TextStyle(
                    fontSize: 13,
                    height: 1.5,
                    color: context.appThemeTokens.inkSoft,
                  ),
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }

  /// Menampilkan konfirmasi sebelum meneruskan permintaan keluar.
  Future<void> _confirmSignOut(BuildContext context) async {
    final confirmed = await showAppConfirmDialog(
      context,
      title: 'Sign out?',
      message:
          'Signing out removes your session from this device. Your papers and reports stay in your workspace.',
      confirmLabel: 'Sign out',
      destructive: true,
    );
    if (confirmed) onSignOutRequested?.call();
  }
}
