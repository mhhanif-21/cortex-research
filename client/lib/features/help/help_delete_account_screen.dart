// Menampilkan konfirmasi hapus akun dengan penegasan ganda sebelum eksekusi.
// Saat port belum tersedia, layar menampilkan pesan jujur dan tidak menghapus.

import 'package:flutter/material.dart';

import '../../core/theme/app_theme_tokens.dart';
import '../../core/ui/app_controls.dart';
import '../../core/ui/app_fields.dart';
import '../../core/ui/app_overlays.dart';
import '../../core/ui/app_state_views.dart';
import 'account_data_port.dart';
import 'help_content.dart';
import 'help_scaffold.dart';

/// Layar konfirmasi hapus akun yang memanggil AccountDataPort secara nyata.
class DeleteAccountConfirmScreen extends StatefulWidget {
  /// Membuat layar konfirmasi dengan port data akun dan aksi selesai.
  const DeleteAccountConfirmScreen({
    super.key,
    this.port = const UnavailableAccountDataPort(),
    this.onDeleted,
    this.onBack,
  });

  final AccountDataPort port;
  final VoidCallback? onDeleted;
  final VoidCallback? onBack;

  @override
  State<DeleteAccountConfirmScreen> createState() =>
      _DeleteAccountConfirmScreenState();
}

class _DeleteAccountConfirmScreenState
    extends State<DeleteAccountConfirmScreen> {
  final TextEditingController _confirmation = TextEditingController();
  AccountDataSnapshot? _status;
  bool _busy = false;

  @override
  void dispose() {
    _confirmation.dispose();
    super.dispose();
  }

  /// Menandakan teks penegasan sudah tepat agar tombol hapus aktif.
  bool get _confirmed =>
      _confirmation.text.trim().toUpperCase() ==
      HelpContent.deleteAccountConfirmationWord;

  /// Menampilkan dialog konfirmasi dan menjalankan hapus akun hanya bila setuju.
  Future<void> _deleteAccount() async {
    final confirmed = await showAppConfirmDialog(
      context,
      title: HelpContent.deleteAccountTitle,
      message: HelpContent.deleteAccountBody,
      confirmLabel: 'Delete account',
      destructive: true,
    );
    if (!confirmed || !mounted) return;
    setState(() {
      _busy = true;
      _status = null;
    });
    final snapshot = await widget.port.deleteAccount(
      confirmation: _confirmation.text.trim().toUpperCase(),
    );
    if (!mounted) return;
    setState(() {
      _busy = false;
      _status = snapshot;
    });
    if (snapshot.isReady) widget.onDeleted?.call();
  }

  @override
  Widget build(BuildContext context) {
    final tokens = context.appThemeTokens;
    return HelpScaffold(
      title: 'Delete account',
      onBack: widget.onBack,
      child: ListView(
        padding: const EdgeInsets.fromLTRB(20, 16, 20, 24),
        children: <Widget>[
          Text(
            HelpContent.deleteAccountTitle,
            style: TextStyle(
              fontSize: 20,
              fontWeight: FontWeight.w700,
              color: tokens.ink,
            ),
          ),
          const SizedBox(height: 10),
          Text(
            HelpContent.deleteAccountBody,
            style: TextStyle(fontSize: 14, height: 1.55, color: tokens.ink2),
          ),
          const SizedBox(height: 16),
          AppTextField(
            label: HelpContent.deleteAccountConfirmLabel,
            controller: _confirmation,
            hint: HelpContent.deleteAccountConfirmationWord,
            enabled: !_busy,
            onChanged: (_) => setState(() {}),
          ),
          if (_status != null) ...<Widget>[
            const SizedBox(height: 16),
            AppStatusBanner(
              key: const ValueKey('delete-account-status'),
              message: _status!.message.isEmpty
                  ? 'Account deletion is not available yet.'
                  : _status!.message,
              tone: _status!.isReady
                  ? AppStatusTone.success
                  : AppStatusTone.error,
            ),
          ],
          const SizedBox(height: 20),
          AppPrimaryButton(
            key: const ValueKey('delete-account-confirm'),
            label: 'Delete account',
            tone: AppButtonTone.danger,
            expand: true,
            loading: _busy,
            onPressed: _confirmed ? _deleteAccount : null,
          ),
          const SizedBox(height: 10),
          AppPrimaryButton(
            label: 'Cancel',
            tone: AppButtonTone.secondary,
            expand: true,
            onPressed: _busy
                ? null
                : (widget.onBack ?? () => Navigator.of(context).maybePop()),
          ),
        ],
      ),
    );
  }
}
