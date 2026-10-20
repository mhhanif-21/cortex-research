// Menyediakan layar Account mandiri agar rute Settings dapat menyambungnya.
// Layar memakai data sesi nyata dan tidak menyimpan state lokal palsu.

import 'package:flutter/material.dart';

import 'settings_account_section.dart';
import 'settings_widgets.dart';

/// Layar akun dengan identitas sesi dan aksi keluar.
class SettingsAccountScreen extends StatelessWidget {
  /// Membuat layar akun dengan label sesi dan aksi keluar.
  const SettingsAccountScreen({
    super.key,
    required this.accountLabel,
    this.onSignOutRequested,
    this.onHelp,
    this.onSendFeedback,
    this.onPrivacy,
    this.onAbout,
  });

  final String accountLabel;
  final VoidCallback? onSignOutRequested;
  final VoidCallback? onHelp;
  final VoidCallback? onSendFeedback;
  final VoidCallback? onPrivacy;
  final VoidCallback? onAbout;

  @override
  Widget build(BuildContext context) {
    return SettingsSubScaffold(
      title: 'Account',
      subtitle: 'Your session and workspace',
      child: ListView(
        padding: EdgeInsets.zero,
        children: <Widget>[
          SettingsAccountSection(
            accountLabel: accountLabel,
            onSignOutRequested: onSignOutRequested,
            onHelp: onHelp,
            onSendFeedback: onSendFeedback,
            onPrivacy: onPrivacy,
            onAbout: onAbout,
          ),
        ],
      ),
    );
  }
}
