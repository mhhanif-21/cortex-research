// Menampilkan Privacy and data memakai AccountDataPort dengan state jujur.
// Export data dan hapus akun tidak pernah mengklaim sukses saat port kosong.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_fields.dart';
import '../../core/ui/app_state_views.dart';
import '../export/export_requested_sheet.dart';
import 'account_data_port.dart';
import 'help_content.dart';
import 'help_delete_account_screen.dart';
import 'help_scaffold.dart';

/// Layar Privacy and data dengan export data dan hapus akun nyata via port.
class PrivacyDataScreen extends StatefulWidget {
  /// Membuat layar privasi dengan port data akun dan callback navigasi.
  const PrivacyDataScreen({
    super.key,
    this.port = const UnavailableAccountDataPort(),
    this.onOpenPrivacy,
    this.onDeleteAccount,
    this.onBack,
  });

  final AccountDataPort port;
  final VoidCallback? onOpenPrivacy;
  final VoidCallback? onDeleteAccount;
  final VoidCallback? onBack;

  @override
  State<PrivacyDataScreen> createState() => _PrivacyDataScreenState();
}

class _PrivacyDataScreenState extends State<PrivacyDataScreen> {
  AccountDataSnapshot? _status;
  bool _busy = false;

  /// Meminta export data dan menampilkan hasil nyata dari port.
  Future<void> _requestExport() async {
    setState(() {
      _busy = true;
      _status = null;
    });
    final snapshot = await widget.port.requestExport();
    if (!mounted) return;
    setState(() {
      _busy = false;
      _status = snapshot;
    });
    if (snapshot.isReady) {
      await showExportRequestedSheet(context, snapshot: snapshot);
    }
  }

  /// Membuka layar konfirmasi hapus akun sesuai callback atau default aman.
  void _openDeleteAccount() {
    if (widget.onDeleteAccount != null) {
      widget.onDeleteAccount!();
      return;
    }
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => DeleteAccountConfirmScreen(port: widget.port),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return HelpScaffold(
      title: 'Privacy and data',
      onBack: widget.onBack,
      child: ListView(
        padding: EdgeInsets.zero,
        children: <Widget>[
          const HelpSectionLabel(label: 'What the app keeps'),
          for (final item in HelpContent.privacyKeeps)
            HelpLinkRow(
              title: item.title,
              subtitle: item.subtitle,
              showChevron: false,
            ),
          const HelpSectionLabel(label: 'Diagnostics'),
          for (final item in HelpContent.privacyDiagnostics)
            AppSwitchRow(
              title: item.title,
              subtitle: item.subtitle,
              value: false,
            ),
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 6, 20, 4),
            child: Text(
              'Diagnostics controls are not available yet.',
              style: TextStyle(
                fontSize: 12,
                color: context.appThemeTokens.inkSoft,
              ),
            ),
          ),
          if (_status != null)
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 4, 20, 0),
              child: AppStatusBanner(
                key: const ValueKey('privacy-data-status'),
                message: _statusMessage(_status!),
                tone: _status!.isReady
                    ? AppStatusTone.success
                    : AppStatusTone.error,
              ),
            ),
          const HelpSectionLabel(label: 'Manage'),
          HelpLinkRow(
            key: const ValueKey('privacy-data-export'),
            title: 'Export my data',
            subtitle: 'A copy of your picks, ratings and reports',
            onTap: _busy ? null : _requestExport,
          ),
          HelpLinkRow(
            key: const ValueKey('privacy-data-policy'),
            title: 'Privacy policy',
            onTap: widget.onOpenPrivacy,
          ),
          HelpLinkRow(
            key: const ValueKey('privacy-data-delete'),
            title: 'Delete account',
            danger: true,
            onTap: _openDeleteAccount,
          ),
          const SizedBox(height: 24),
        ],
      ),
    );
  }

  /// Menyusun pesan status export yang jujur sesuai hasil port.
  String _statusMessage(AccountDataSnapshot snapshot) {
    if (snapshot.message.isNotEmpty) {
      if (snapshot.isReady && snapshot.exportUrl != null) {
        return '${snapshot.message} ${snapshot.exportUrl}';
      }
      return snapshot.message;
    }
    if (snapshot.isReady && snapshot.exportUrl != null) {
      return 'Your export is ready: ${snapshot.exportUrl}';
    }
    return 'Export data is not available yet.';
  }
}
